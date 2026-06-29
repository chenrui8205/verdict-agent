"""UMA on-chain reader for Corpus A labels (Polymarket / uma_dvm).

Uses only free point ``eth_call``s (no archive ``getLogs``), batched via JSON-RPC
2.0 batch requests for throughput:

  1. ``adapter.questions(questionID)``  -> requestTimestamp + on-chain ancillary (L2)
  2. ``oo.getRequest(adapter, YES_OR_NO_QUERY, ts, ancillary)`` -> disputer (label),
     proposer, settled, proposedPrice, resolvedPrice.

A non-zero ``disputer`` means the proposal was challenged and routed to the UMA
DVM — that is the ``uma_dvm`` dispute label.
"""
from __future__ import annotations

import time

import requests
from eth_abi import encode as abi_encode
from eth_utils import keccak

from verdict import config

IDENTIFIER = b"YES_OR_NO_QUERY".ljust(32, b"\x00")
SEL_QUESTIONS = "0x" + keccak(text="questions(bytes32)").hex()[:8]
SEL_OPTIMISTIC_ORACLE = "0x" + keccak(text="optimisticOracle()").hex()[:8]
SEL_GET_REQUEST = "0x" + keccak(text="getRequest(address,bytes32,uint256,bytes)").hex()[:8]
WAD = 10**18


def _i256(word_hex: str) -> int:
    v = int(word_hex, 16)
    return v - (1 << 256) if v >= (1 << 255) else v


class UMAChain:
    def __init__(self, adapter: str | None = None, endpoints: list[str] | None = None):
        self.adapter = (adapter or config.POLYMARKET_UMA_ADAPTERS[0]).lower()
        self.endpoints = endpoints or config.POLYGON_RPCS
        self._i = 0
        self.session = requests.Session()
        self.session.headers["User-Agent"] = config.USER_AGENT
        self._oo: str | None = None

    # --- transport ---
    def _post(self, payload):
        last = None
        for _ in range(len(self.endpoints) * 2):
            ep = self.endpoints[self._i % len(self.endpoints)]
            try:
                r = self.session.post(ep, json=payload, timeout=config.HTTP_TIMEOUT)
                r.raise_for_status()
                return r.json()
            except Exception as e:
                last = e
                self._i += 1
                time.sleep(0.25)
        raise RuntimeError(f"RPC failed: {last}")

    def _call_one(self, to: str, data: str) -> str | None:
        for attempt in range(4):
            try:
                j = self._post({"jsonrpc": "2.0", "method": "eth_call",
                                "params": [{"to": to, "data": data}, "latest"], "id": 1})
                return j.get("result")
            except Exception:
                time.sleep(0.4 * (attempt + 1))
        return None

    def _batch_once(self, calls: list[tuple[str, str]], chunk: int) -> list[str | None]:
        """One pass: returns hex result, or None on revert/transient failure."""
        out: list[str | None] = [None] * len(calls)
        for base in range(0, len(calls), chunk):
            grp = calls[base:base + chunk]
            payload = [{"jsonrpc": "2.0", "method": "eth_call",
                        "params": [{"to": to, "data": data}, "latest"], "id": base + k}
                       for k, (to, data) in enumerate(grp)]
            resp = None
            for attempt in range(3):  # retry the whole chunk before giving up
                try:
                    resp = self._post(payload)
                    break
                except Exception:
                    time.sleep(0.5 * (attempt + 1))
            if not isinstance(resp, list):
                continue  # leave as None; the retry pass in fetch_* will re-attempt
            by_id = {r["id"]: r for r in resp}
            for k in range(len(grp)):
                r = by_id.get(base + k)
                out[base + k] = r.get("result") if r and "error" not in r else None
            time.sleep(config.REQUEST_PAUSE_S)
        return out

    def _batch_calls(self, calls: list[tuple[str, str]], chunk: int = 40,
                     rounds: int = 4) -> list[str | None]:
        """Resilient batched eth_calls. Re-attempts entries that came back None across
        several rounds with backoff so a transient RPC failure can't silently drop a
        whole adapter (genuine reverts stay None — they re-fail identically)."""
        out: list[str | None] = [None] * len(calls)
        pending = list(range(len(calls)))
        for rnd in range(rounds):
            if not pending:
                break
            sub = [calls[i] for i in pending]
            res = self._batch_once(sub, chunk)
            still: list[int] = []
            for idx, r in zip(pending, res):
                if r is not None:
                    out[idx] = r
                else:
                    still.append(idx)
            if len(still) == len(pending):  # no progress -> likely real reverts, stop early
                if rnd >= 1:
                    break
            pending = still
            if pending:
                time.sleep(0.8 * (rnd + 1))
        return out

    # --- contract reads ---
    def optimistic_oracle(self) -> str:
        if self._oo is None:
            res = self._call_one(self.adapter, SEL_OPTIMISTIC_ORACLE)
            self._oo = "0x" + res[-40:] if res and int(res, 16) != 0 else None
            if not self._oo:
                raise RuntimeError("could not resolve optimisticOracle() on adapter")
        return self._oo

    @staticmethod
    def _parse_questions(h: str | None) -> tuple[int, bytes] | None:
        """-> (requestTimestamp, ancillary_bytes). None on revert/empty."""
        if not h or len(h) < 130:
            return None
        h = h[2:]
        words = [h[i:i + 64] for i in range(0, len(h), 64)]
        ts = int(words[0], 16)
        # ancillary is the trailing dynamic `bytes`; find its offset pointer
        for wi in range(min(16, len(words))):
            off = int(words[wi], 16)
            if off and off % 32 == 0 and off * 2 + 64 <= len(h):
                ln = int(h[off * 2:off * 2 + 64], 16)
                start = (off + 32) * 2
                if 0 < ln < 200_000 and start + ln * 2 <= len(h):
                    data = bytes.fromhex(h[start:start + ln * 2])
                    if b"res_data" in data or b"q:" in data[:8] or b"title" in data[:48]:
                        return ts, data
        return None  # no real ancillary (e.g. adapter purged storage on resolve) -> skip

    @staticmethod
    def _parse_get_request(h: str | None) -> dict | None:
        if not h or len(h) < 2 + 64 * 13:
            return None
        h = h[2:]
        w = [h[i:i + 64] for i in range(0, len(h), 64)]
        return {
            "proposer": "0x" + w[0][-40:],
            "disputer": "0x" + w[1][-40:],
            "settled": int(w[3], 16),
            "proposed_price": _i256(w[11]) / WAD,
            "resolved_price": _i256(w[12]) / WAD,
            "disputed": int(w[1], 16) != 0,
        }

    # --- batched pipeline over many questionIDs ---
    def fetch_questions(self, qids: list[str]) -> dict[str, tuple[int, bytes]]:
        calls = [(self.adapter, SEL_QUESTIONS + q[2:].rjust(64, "0")) for q in qids]
        res = self._batch_calls(calls, chunk=60)  # small payloads
        out: dict[str, tuple[int, bytes]] = {}
        for q, r in zip(qids, res):
            p = self._parse_questions(r)
            if p:
                out[q] = p
        return out

    def fetch_requests(self, items: list[tuple[str, int, bytes]]) -> dict[str, dict]:
        """items: (qid, requestTimestamp, ancillary). -> {qid: request dict}."""
        oo = self.optimistic_oracle()
        calls = []
        for _q, ts, anc in items:
            data = SEL_GET_REQUEST + abi_encode(
                ["address", "bytes32", "uint256", "bytes"], [self.adapter, IDENTIFIER, ts, anc]
            ).hex()
            calls.append((oo, data))
        res = self._batch_calls(calls, chunk=20)  # large ancillary payloads
        out: dict[str, dict] = {}
        for (q, _ts, _anc), r in zip(items, res):
            p = self._parse_get_request(r)
            if p:
                out[q] = p
        return out
