"""Minimal multi-endpoint Polygon JSON-RPC client + UMA OOv2 log decoding.

Used to derive Corpus A (Polymarket / uma_dvm) dispute labels from the chain of
record. The UMA OptimisticOracleV2 ``Settle`` event carries, in a single log:

  * ``requester``  (indexed) — Polymarket's UMA CTF adapter
  * ``proposer``   (indexed)
  * ``disputer``   (indexed) — **non-zero iff the proposal was disputed** (the label)
  * ``identifier`` (bytes32) — ``YES_OR_NO_QUERY``
  * ``timestamp``  (uint256)
  * ``ancillaryData`` (bytes) — the **L2 pin**: on-chain question/source text
  * ``price``      (int256)  — the final settled value
  * ``payout``     (uint256)

So one ``Settle`` scan yields the universe, the dispute label, the final value,
and the on-chain ancillary data. ``DisputePrice`` is scanned separately to recover
the *proposed* value for the disputed subset.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import requests
from eth_abi import decode as abi_decode
from eth_utils import keccak

from verdict import config

# --- event topics (keccak of the canonical signatures) ---
SETTLE_TOPIC = "0x" + keccak(
    text="Settle(address,address,address,bytes32,uint256,bytes,int256,uint256)"
).hex()
DISPUTE_TOPIC = "0x" + keccak(
    text="DisputePrice(address,address,address,bytes32,uint256,bytes,int256)"
).hex()
PROPOSE_TOPIC = "0x" + keccak(
    text="ProposePrice(address,address,bytes32,uint256,bytes,int256,uint256,address)"
).hex()


def _topic_addr(addr: str) -> str:
    """Left-pad a 20-byte address to a 32-byte indexed topic."""
    return "0x" + "0" * 24 + addr.lower().replace("0x", "")


@dataclass
class SettleEvent:
    requester: str
    proposer: str
    disputer: str
    identifier: bytes
    timestamp: int
    ancillary: bytes
    price: int
    payout: int
    block: int
    tx: str

    @property
    def disputed(self) -> bool:
        return int(self.disputer, 16) != 0

    @property
    def ancillary_text(self) -> str:
        try:
            return self.ancillary.decode("utf-8", errors="replace")
        except Exception:
            return ""


class PolygonRPC:
    """Failover JSON-RPC client with self-tuning ``eth_getLogs`` windowing."""

    def __init__(self, endpoints: list[str] | None = None):
        self.endpoints = endpoints or config.POLYGON_RPCS
        if not self.endpoints:
            raise RuntimeError("no Polygon RPC endpoint configured")
        self._i = 0
        self.session = requests.Session()
        self.session.headers["User-Agent"] = config.USER_AGENT

    def _post(self, payload: dict) -> dict:
        last_err = None
        for _ in range(len(self.endpoints) * 2):
            ep = self.endpoints[self._i % len(self.endpoints)]
            try:
                r = self.session.post(ep, json=payload, timeout=config.HTTP_TIMEOUT)
                r.raise_for_status()
                j = r.json()
                if "error" in j:
                    raise RuntimeError(j["error"])
                return j
            except Exception as e:  # rotate endpoint on any failure
                last_err = e
                self._i += 1
                time.sleep(0.2)
        raise RuntimeError(f"all RPC endpoints failed: {last_err}")

    def call(self, method: str, params: list) -> object:
        return self._post({"jsonrpc": "2.0", "method": method, "params": params, "id": 1})["result"]

    def block_number(self) -> int:
        return int(self.call("eth_blockNumber", []), 16)

    def _raw_logs(self, address: str, topics: list, frm: int, to: int) -> list[dict]:
        return self.call(
            "eth_getLogs",
            [{"address": address, "fromBlock": hex(frm), "toBlock": hex(to), "topics": topics}],
        )

    def get_logs(self, address: str, topics: list, frm: int, to: int, window: int = 45000) -> list[dict]:
        """Scan ``[frm, to]`` in windows, bisecting on range/size errors."""
        out: list[dict] = []
        start = frm
        while start <= to:
            end = min(start + window - 1, to)
            try:
                out.extend(self._raw_logs(address, topics, start, end))
                start = end + 1
            except Exception as e:
                msg = str(e).lower()
                too_big = any(k in msg for k in ("range", "limit", "more than", "exceed", "10000", "query returned"))
                if too_big and window > 1000:
                    window = max(1000, window // 2)
                    continue
                # transient: shrink once and retry, else skip the window
                if window > 2000:
                    window //= 2
                    continue
                start = end + 1
            time.sleep(0.05)
        return out


def decode_settle(log: dict) -> SettleEvent:
    t = log["topics"]
    requester = "0x" + t[1][-40:]
    proposer = "0x" + t[2][-40:]
    disputer = "0x" + t[3][-40:]
    identifier, timestamp, ancillary, price, payout = abi_decode(
        ["bytes32", "uint256", "bytes", "int256", "uint256"], bytes.fromhex(log["data"][2:])
    )
    return SettleEvent(
        requester=requester, proposer=proposer, disputer=disputer,
        identifier=identifier, timestamp=timestamp, ancillary=ancillary,
        price=price, payout=payout,
        block=int(log["blockNumber"], 16), tx=log["transactionHash"],
    )


def decode_dispute_proposed(log: dict) -> tuple[int, int, int]:
    """Return (timestamp, proposedPrice, block) from a DisputePrice log."""
    _ident, timestamp, _anc, proposed = abi_decode(
        ["bytes32", "uint256", "bytes", "int256"], bytes.fromhex(log["data"][2:])
    )
    return timestamp, proposed, int(log["blockNumber"], 16)
