#!/usr/bin/env python3
"""
node-kernel2.py — Force-Basis Node Kernel (mode1)
Basis Alphabet: ASCII Standard
Record Delimiter: ' . '
Accepts: mode2-policy decimal reciprocals, 'force-input<id>.txt' files, or raw delimited records.
"""

import hashlib
import json
import math
import os
import re
import sys
from decimal import Decimal, InvalidOperation, getcontext
from pathlib import Path
from typing import Dict, List, Tuple

# High-precision decimal context for 256-bit bigint reciprocals
getcontext().prec = 100

DELIMITER = " . "
BASIS_RAW = (
    "Hydrogen . Helium . Lithium . Beryllium . Boron . Carbon . Nitrogen . Oxygen . "
    "Fluorine . Neon . Sodium . Magnesium . Aluminium . Silicon . Phosphorus . Sulfur . "
    "Chlorine . Argon . Potassium . Calcium . Scandium . Titanium . Vanadium . Chromium . "
    "Manganese . Iron . Cobalt . Nickel . Copper . Zinc . Gallium . Germanium . Arsenic . "
    "Selenium . Bromine . Krypton . Rubidium . Strontium . Yttrium . Zirconium . Niobium . "
    "Molybdenum . Technetium . Ruthenium . Rhodium . Palladium . Silver . Cadmium . Indium . "
    "Tin . Antimony . Tellurium . Iodine . Xenon . Caesium . Barium . Lanthanum . Cerium . "
    "Praseodymium . Neodymium . Promethium . Samarium . Europium . Gadolinium . Terbium . "
    "Dysprosium . Holmium . Erbium . Thulium . Ytterbium . Lutetium . Hafnium . Tantalum . "
    "Tungsten . Rhenium . Osmium . Iridium . Platinum . Gold . Mercury . Thallium . Lead . "
    "Bismuth . Polonium . Astatine . Radon . Francium . Radium . Actinium . Thorium . "
    "Protactinium . Uranium . Neptunium . Plutonium . Americium . Curium . Berkelium . "
    "Californium . Einsteinium . Fermium . Mendelevium . Nobelium . Lawrencium . "
    "Rutherfordium . Dubnium . Seaborgium . Bohrium . Hassium . Meitnerium . Darmstadtium . "
    "Roentgenium . Copernicium . Nihonium . Flerovium . Moscovium . Livermorium . "
    "Tennessine . Oganesson . Up quark . Down quark . Charm quark . Strange quark . "
    "Top quark . Bottom quark . Electron . Electron neutrino . Muon . Muon neutrino . "
    "Tau . Tau neutrino . Photon . Gluon . W boson . Z boson . Higgs boson"
)


def record_to_bigint(record: str) -> int:
    """Hash an ASCII record to a deterministic 256-bit bigint."""
    ascii_bytes = record.strip().encode("ascii", errors="strict")
    return int(hashlib.sha256(ascii_bytes).hexdigest(), 16)


def bigint_to_reciprocal(value: int) -> Decimal:
    """Compute the high-precision decimal reciprocal of a non-zero bigint."""
    if value == 0:
        raise ValueError("Cannot take reciprocal of zero.")
    return Decimal(1) / Decimal(value)


def reciprocal_to_features(rec: Decimal, width: int = 16) -> List[float]:
    """
    Project a high-precision decimal reciprocal into a normalized feature vector
    using its log-magnitude and leading significant digits for ML processing.
    """
    if rec <= 0:
        return [0.0] * (width + 1)

    sci = f"{rec:.{width}e}"
    mantissa_str, exp_str = sci.split("e")
    digits = [int(ch) / 9.0 for ch in mantissa_str if ch.isdigit()][:width]
    while len(digits) < width:
        digits.append(0.0)

    # Normalize exponent around typical 256-bit reciprocal scale (~ -77)
    exp_norm = (int(exp_str) + 77.0) / 10.0
    return [exp_norm] + digits


class NodeKernel2:
    """
    Generic Python-driven ML kernel trained on force-basis decimal reciprocals.
    Uses a Gaussian RBF kernel associative model to bias incoming force-inputs
    toward the learned basis manifold and emit interoperable force-outputs.
    """

    def __init__(self, basis_records: List[str], gamma: float = 1.5, lr: float = 0.05):
        self.records: List[str] = basis_records
        self.bigints: List[int] = [record_to_bigint(r) for r in self.records]
        self.reciprocals: List[Decimal] = [bigint_to_reciprocal(b) for b in self.bigints]
        self.features: List[List[float]] = [reciprocal_to_features(r) for r in self.reciprocals]
        self.gamma: float = gamma
        self.lr: float = lr
        self.weights: List[float] = [1.0 / len(self.records)] * len(self.records)
        self._train_self_consistency(epochs=25)

    @staticmethod
    def _sq_dist(a: List[float], b: List[float]) -> float:
        return sum((x - y) ** 2 for x, y in zip(a, b))

    def _rbf(self, a: List[float], b: List[float]) -> float:
        return math.exp(-self.gamma * self._sq_dist(a, b))

    def _train_self_consistency(self, epochs: int = 25) -> None:
        """
        Iterative kernel weight optimization so each basis vector reconstructs
        its own energy density across the force-basis manifold.
        """
        n = len(self.features)
        gram = [
            [self._rbf(self.features[i], self.features[j]) for j in range(n)]
            for i in range(n)
        ]

        for _ in range(epochs):
            for i in range(n):
                pred = sum(self.weights[j] * gram[i][j] for j in range(n))
                error = 1.0 - pred
                for j in range(n):
                    self.weights[j] += self.lr * error * gram[i][j] / n

        # Normalize weights to preserve positive probability-like mass
        total = sum(abs(w) for w in self.weights) or 1.0
        self.weights = [abs(w) / total for w in self.weights]

    def infer(self, force_inputs: List[Decimal], top_k: int = 3) -> Dict[str, object]:
        """
        Accept mode2-policy decimal reciprocals and return force-input-biased
        force-outputs along with the top resonant basis records.
        """
        biased_outputs: List[Decimal] = []
        resonances: List[Tuple[str, float]] = []

        for fin in force_inputs:
            fvec = reciprocal_to_features(fin)
            activations = [
                self.weights[i] * self._rbf(fvec, self.features[i])
                for i in range(len(self.features))
            ]
            act_sum = sum(activations) or 1.0
            norm_act = [a / act_sum for a in activations]

            # Compute force-input biased output as a weighted harmonic blend
            # between the incoming force-input and the resonant basis reciprocals.
            basis_blend = sum(
                (Decimal(str(norm_act[i])) * self.reciprocals[i] for i in range(len(self.reciprocals))),
                Decimal(0),
            )
            biased = (fin + basis_blend) / Decimal(2)
            biased_outputs.append(biased)

            # Track strongest basis resonances for interpretability
            ranked = sorted(
                zip(self.records, norm_act), key=lambda pair: pair[1], reverse=True
            )[:top_k]
            resonances.extend(ranked)

        # Aggregate resonance scores across all inputs in the batch
        agg: Dict[str, float] = {}
        for name, score in resonances:
            agg[name] = agg.get(name, 0.0) + score
        top_resonances = sorted(agg.items(), key=lambda x: x[1], reverse=True)[:top_k]

        return {
            "force_outputs": biased_outputs,
            "top_resonances": top_resonances,
        }

    def export_state(self, path: str) -> None:
        """Export kernel state for interoperability with other node-kernels."""
        payload = {
            "kernel": "node-kernel2",
            "basis_count": len(self.records),
            "gamma": self.gamma,
            "weights": self.weights,
            "records": self.records,
        }
        Path(path).write_text(json.dumps(payload, indent=2), encoding="ascii")


def parse_force_input_text(raw: str) -> List[Decimal]:
    """
    Parse mode2-policy force-inputs from raw text or file contents.
    Supports:
      1. Decimal reciprocals (scientific or fixed notation, newline/comma/space separated)
      2. Raw ' . '-delimited ASCII records (auto-converted via hash + reciprocal)
    """
    cleaned = raw.strip()
    if not cleaned:
        return []

    # Check if input is raw ' . '-delimited records
    if DELIMITER in cleaned:
        records = [r.strip() for r in cleaned.split(DELIMITER) if r.strip()]
        return [bigint_to_reciprocal(record_to_bigint(r)) for r in records]

    # Otherwise extract decimal / scientific-notation tokens
    tokens = re.split(r"[\s,;]+", cleaned)
    decimals: List[Decimal] = []
    for tok in tokens:
        if not tok:
            continue
        try:
            val = Decimal(tok)
            if val > 0:
                decimals.append(val)
        except InvalidOperation:
            # Fallback: treat non-numeric token as a single ASCII record
            decimals.append(bigint_to_reciprocal(record_to_bigint(tok)))
    return decimals


def load_force_input_file(filepath: str) -> List[Decimal]:
    """Load and parse a 'force-input<id>.txt' file."""
    path = Path(filepath)
    if not path.is_file():
        raise FileNotFoundError(f"Input file not found: {filepath}")
    content = path.read_text(encoding="ascii", errors="ignore")
    return parse_force_input_text(content)


def format_result(result: Dict[str, object]) -> str:
    """Format force-outputs cleanly for terminal display or piping."""
    lines = ["force-outputs:"]
    for idx, val in enumerate(result["force_outputs"], start=1):
        lines.append(f"  [{idx}] {val:.30e}")
    lines.append("resonant-basis:")
    for name, score in result["top_resonances"]:
        lines.append(f"  - {name} ({score:.4f})")
    return "\n".join(lines)


def run_chat_interface(kernel: NodeKernel2) -> None:
    """Interactive chat interface for node-kernel2."""
    print("node-kernel2 initialized (135 basis records: 118 elements + 17 particles).")
    print("Enter mode2 decimal reciprocals, a 'force-input<id>.txt' filename, or ' . '-delimited records.")
    print("Commands: 'export <file.json>', 'save <force-output.txt>', 'help', 'exit'\n")

    last_outputs: List[Decimal] = []

    while True:
        try:
            user_input = input("force-input> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting node-kernel2.")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            print("Exiting node-kernel2.")
            break
        if user_input.lower() == "help":
            print(
                "  <decimal ...>        : Run inference on mode2 reciprocal values\n"
                "  force-input<id>.txt  : Load and run inference from a text file\n"
                "  A . B . C            : Hash & reciprocate raw ASCII records on the fly\n"
                "  save <file.txt>      : Write last force-outputs to a file\n"
                "  export <file.json>   : Export kernel weights for another node-kernel\n"
            )
            continue
        if user_input.lower().startswith("export "):
            out_path = user_input.split(maxsplit=1)[1].strip()
            kernel.export_state(out_path)
            print(f"Kernel state exported to {out_path}\n")
            continue
        if user_input.lower().startswith("save "):
            out_path = user_input.split(maxsplit=1)[1].strip()
            if not last_outputs:
                print("No force-outputs available to save yet.\n")
                continue
            Path(out_path).write_text(
                "\n".join(f"{v:.50e}" for v in last_outputs) + "\n", encoding="ascii"
            )
            print(f"Saved {len(last_outputs)} force-outputs to {out_path}\n")
            continue

        # Detect file input (e.g., force-input1.txt or any existing file path)
        if os.path.isfile(user_input) or re.fullmatch(r"force-input[\w-]*\.txt", user_input):
            try:
                force_inputs = load_force_input_file(user_input)
            except FileNotFoundError as exc:
                print(f"Error: {exc}\n")
                continue
        else:
            force_inputs = parse_force_input_text(user_input)

        if not force_inputs:
            print("No valid force-inputs detected.\n")
            continue

        result = kernel.infer(force_inputs)
        last_outputs = result["force_outputs"]
        print(format_result(result) + "\n")


def main() -> None:
    basis_records = [r.strip() for r in BASIS_RAW.split(DELIMITER) if r.strip()]
    kernel = NodeKernel2(basis_records)

    # Support direct CLI execution: python node-kernel2.py force-input1.txt [force-input2.txt ...]
    if len(sys.argv) > 1:
        for arg in sys.argv[1:]:
            try:
                force_inputs = load_force_input_file(arg)
                result = kernel.infer(force_inputs)
                print(f"=== {arg} ===")
                print(format_result(result) + "\n")
            except FileNotFoundError as exc:
                print(f"Error: {exc}", file=sys.stderr)
        return

    run_chat_interface(kernel)


if __name__ == "__main__":
    main()