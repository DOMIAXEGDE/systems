import json
import math
from decimal import Decimal, getcontext
from pathlib import Path
from typing import List, Dict, Any

# High-precision decimal context for BigInt reciprocals
getcontext().prec = 64

RECORD_DELIMITER = " . "

RAW_INPUT = (
    "charm . top . down . strange . bottom . up . tau . muon . electron . "
    "electron neutrino . muon neutrino . tau neutrino . photon . gluon . "
    "z boson . w boson . quark . lepton . gauge boson . higgs boson"
)


def hash_record_to_bigint(record: str) -> int:
    """Deterministically hash an ASCII Standard record to a BigInt."""
    encoded = record.strip().encode("ascii")
    return int.from_bytes(encoded, byteorder="big")


def compute_force_inputs(delimited_input: str) -> List[Dict[str, Any]]:
    """Split records by ' . ', hash to BigInt, and take decimal reciprocals."""
    records = [r.strip() for r in delimited_input.split(RECORD_DELIMITER) if r.strip()]
    basis = []
    for rec in records:
        h = hash_record_to_bigint(rec)
        recip = Decimal(1) / Decimal(h) if h != 0 else Decimal(0)
        basis.append({
            "record": rec,
            "bigint_hash": h,
            "force_input": recip,
        })
    return basis


class NodeKernel:
    """
    Generic Python-driven ML node-kernel biased by reciprocal force-inputs.
    Designed to interoperate with previous and future node-kernel states via JSON.
    """

    def __init__(self, kernel_id: str, basis_records: List[Dict[str, Any]], learning_rate: float = 0.05):
        self.kernel_id = kernel_id
        self.basis_records = basis_records
        self.learning_rate = learning_rate
        self.dim = len(basis_records)

        # Log-scaled normalized basis vector derived from exact decimal reciprocals
        # Prevents floating-point underflow while preserving exact reciprocal ordering
        self.force_bias: List[float] = [
            self._scale_reciprocal(item["force_input"]) for item in basis_records
        ]

        # Trainable weight matrix (dim x dim) initialized near identity + force bias
        self.weights: List[List[float]] = [
            [
                (1.0 if i == j else 0.01 * self.force_bias[j])
                for j in range(self.dim)
            ]
            for i in range(self.dim)
        ]
        self.interaction_history: List[Dict[str, Any]] = []

    @staticmethod
    def _scale_reciprocal(recip: Decimal) -> float:
        """Map high-precision Decimal reciprocal into a stable ML float in (0, 1]."""
        if recip <= 0:
            return 0.0
        # Use negative log10 magnitude inverted into a bounded activation
        mag = float(-recip.log10())
        return 1.0 / (1.0 + math.log1p(max(mag, 0.0)))

    def _align_vector(self, incoming_reciprocals: List[Decimal]) -> List[float]:
        """Project arbitrary-length mode2 force-inputs onto this kernel's dimension."""
        scaled = [self._scale_reciprocal(r) for r in incoming_reciprocals]
        if not scaled:
            return [0.0] * self.dim
        aligned = [scaled[i % len(scaled)] for i in range(self.dim)]
        return aligned

    def forward(self, mode2_force_inputs: List[Decimal]) -> List[float]:
        """Compute force-input biased outputs (force-outputs) via tanh projection."""
        x = self._align_vector(mode2_force_inputs)
        outputs = []
        for i in range(self.dim):
            dot = sum(self.weights[i][j] * x[j] for j in range(self.dim))
            biased = math.tanh(dot + self.force_bias[i])
            outputs.append(biased)
        return outputs

    def adapt(self, mode2_force_inputs: List[Decimal], target_shift: float = 0.1) -> List[float]:
        """Online Hebbian-style weight update biased by the kernel's force-basis."""
        x = self._align_vector(mode2_force_inputs)
        y = self.forward(mode2_force_inputs)
        for i in range(self.dim):
            error = (self.force_bias[i] + target_shift) - y[i]
            for j in range(self.dim):
                self.weights[i][j] += self.learning_rate * error * x[j]
        return y

    def link_kernel(self, other_state_path: str) -> None:
        """Merge weights from a previous or peer node-kernel JSON state."""
        data = json.loads(Path(other_state_path).read_text(encoding="utf-8"))
        peer_bias = data.get("force_bias", [])
        if not peer_bias:
            return
        for i in range(self.dim):
            peer_val = peer_bias[i % len(peer_bias)]
            self.force_bias[i] = 0.5 * (self.force_bias[i] + peer_val)

    def save_state(self, path: str) -> None:
        """Persist kernel state for future node-kernel implementations."""
        payload = {
            "kernel_id": self.kernel_id,
            "records": [b["record"] for b in self.basis_records],
            "bigint_hashes": [str(b["bigint_hash"]) for b in self.basis_records],
            "force_inputs": [str(b["force_input"]) for b in self.basis_records],
            "force_bias": self.force_bias,
            "weights": self.weights,
        }
        Path(path).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def chat_interface(self) -> None:
        """Interactive CLI accepting mode2 decimal reciprocals and returning force-outputs."""
        print(f"=== Node-Kernel Chat Interface [{self.kernel_id}] ===")
        print("Enter mode2 force-inputs (comma-separated decimals), 'save <file>', 'link <file>', or 'exit'.")
        while True:
            try:
                user_line = input("\nforce-input> ").strip()
            except (EOFError, KeyboardInterrupt):
                break

            if not user_line or user_line.lower() == "exit":
                break

            if user_line.startswith("save "):
                target = user_line.split(" ", 1)[1].strip()
                self.save_state(target)
                print(f"Kernel state saved to {target}")
                continue

            if user_line.startswith("link "):
                target = user_line.split(" ", 1)[1].strip()
                self.link_kernel(target)
                print(f"Linked peer kernel state from {target}")
                continue

            try:
                decimals = [Decimal(tok.strip()) for tok in user_line.split(",") if tok.strip()]
            except Exception as exc:
                print(f"Invalid force-input format: {exc}")
                continue

            force_outputs = self.adapt(decimals)
            top_indices = sorted(range(self.dim), key=lambda idx: force_outputs[idx], reverse=True)[:5]

            print("force-outputs (top 5 biased basis resonances):")
            for idx in top_indices:
                rec_name = self.basis_records[idx]["record"]
                print(f"  {rec_name:<18} -> {force_outputs[idx]:.8f}")


if __name__ == "__main__":
    basis = compute_force_inputs(RAW_INPUT)
    print(f"Initialized force-basis with {len(basis)} records:")
    for entry in basis:
        print(f"  {entry['record']:<18} | hash={entry['bigint_hash']} | recip={entry['force_input']:.12E}")

    kernel = NodeKernel(kernel_id="standard-model-v1", basis_records=basis)
    kernel.chat_interface()