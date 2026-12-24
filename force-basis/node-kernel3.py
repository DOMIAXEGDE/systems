from decimal import Decimal, getcontext
from pathlib import Path
from typing import List, Dict

# Set high precision for 1 / bigint reciprocal calculations
getcontext().prec = 50


def ascii_to_bigint(text: str) -> int:
    """Hash an ASCII string into a big-endian integer configuration."""
    return int.from_bytes(text.encode("ascii"), byteorder="big")


def to_force_value(text: str) -> Decimal:
    """Compute the reciprocal force value: 1 / ascii-integer-configuration."""
    bigint = ascii_to_bigint(text)
    if bigint == 0:
        return Decimal("0")
    return Decimal("1") / Decimal(bigint)


def parse_records(raw_input: str, delimiter: str = " . ") -> List[Dict[str, object]]:
    """Split record-delimited input and compute bigint + reciprocal force-inputs."""
    records = [r.strip() for r in raw_input.split(delimiter) if r.strip()]
    parsed = []
    for rec in records:
        bigint = ascii_to_bigint(rec)
        force_val = Decimal("1") / Decimal(bigint)
        parsed.append({"record": rec, "bigint": bigint, "force_input": force_val})
    return parsed


def parse_mode2_stream(raw_text: str, delimiter: str = " . ") -> List[Decimal]:
    """Parse a ' . ' delimited string of decimals or ASCII records into force-inputs."""
    tokens = [t.strip() for t in raw_text.split(delimiter) if t.strip()]
    force_inputs: List[Decimal] = []
    for tok in tokens:
        try:
            force_inputs.append(Decimal(tok))
        except Exception:
            force_inputs.append(to_force_value(tok))
    return force_inputs


class ForceBasisNodeKernel:
    """
    Generic Python ML node-kernel operating on reciprocal ASCII force-inputs.
    Supports: target force value -> signal through -> feedback -> update target.
    """

    def __init__(
        self,
        target_text: str = "learn",
        seed_records: str = "target force value . signal through . feedback . update target force value from feedback",
        learning_rate: str = "0.05",
    ):
        self.target_text = target_text
        self.target_force_value: Decimal = to_force_value(target_text)
        self.learning_rate: Decimal = Decimal(learning_rate)

        self.basis = parse_records(seed_records)
        self.weights: List[Decimal] = [Decimal("1.0") for _ in self.basis]
        self.bias: Decimal = Decimal("0.0")

    def signal_through(self, force_inputs: List[Decimal]) -> Decimal:
        """Pass force-inputs through the kernel weights to produce a biased force-output."""
        total = self.bias
        for i, f_in in enumerate(force_inputs):
            w = self.weights[i % len(self.weights)]
            total += f_in * w
        return total / Decimal(max(len(force_inputs), 1))

    def compute_feedback(self, force_output: Decimal) -> Decimal:
        """Calculate signed feedback error relative to the target force value."""
        return self.target_force_value - force_output

    def update_from_feedback(self, force_inputs: List[Decimal], feedback: Decimal) -> None:
        """Update kernel weights, bias, and adapt the target force value from feedback."""
        for i, f_in in enumerate(force_inputs):
            idx = i % len(self.weights)
            self.weights[idx] += self.learning_rate * feedback * f_in
        self.bias += self.learning_rate * feedback

        # Update target force value from feedback (adaptive target drift)
        self.target_force_value += (self.learning_rate * Decimal("0.1")) * feedback

    def step(self, force_inputs: List[Decimal]) -> Dict[str, Decimal]:
        """Run one full cycle: signal through -> feedback -> update target force value."""
        force_output = self.signal_through(force_inputs)
        feedback = self.compute_feedback(force_output)
        self.update_from_feedback(force_inputs, feedback)
        return {
            "force_output": force_output,
            "feedback": feedback,
            "updated_target_force_value": self.target_force_value,
        }

    def ingest_txt_file(self, filepath: str, delimiter: str = " . ") -> Dict[str, Decimal]:
        """Read a ' . ' delimited .txt file and run a kernel step on its force-inputs."""
        path = Path(filepath).expanduser()
        if not path.is_file() or path.suffix.lower() != ".txt":
            raise FileNotFoundError(f"Valid .txt file not found: {filepath}")

        content = path.read_text(encoding="ascii")
        force_inputs = parse_mode2_stream(content, delimiter=delimiter)
        if not force_inputs:
            raise ValueError(f"No valid records found in {filepath}")

        return self.step(force_inputs)

    def chat_interface(self) -> None:
        """
        Interactive chat interface accepting mode2-policy force-inputs:
        - Path to a ' . ' delimited .txt file
        - Direct ' . ' delimited decimals or ASCII records
        """
        print(f"Node-Kernel initialized | Target ('{self.target_text}'): {self.target_force_value:.12e}")
        print("Enter a .txt filepath, decimals, or ' . ' delimited ASCII records. Type 'exit' to quit.\n")

        while True:
            user_msg = input("mode2-input > ").strip()
            if user_msg.lower() in {"exit", "quit"}:
                break
            if not user_msg:
                continue

            # Check if input is a .txt file path
            candidate = Path(user_msg.strip('"').strip("'")).expanduser()
            if candidate.suffix.lower() == ".txt":
                try:
                    result = self.ingest_txt_file(str(candidate))
                    print(f"[loaded: {candidate.name}]")
                except (FileNotFoundError, ValueError, UnicodeDecodeError) as err:
                    print(f"file-error    : {err}\n")
                    continue
            else:
                force_inputs = parse_mode2_stream(user_msg)
                if not force_inputs:
                    continue
                result = self.step(force_inputs)

            print(f"force-output  : {result['force_output']:.12e}")
            print(f"feedback      : {result['feedback']:.12e}")
            print(f"target-force  : {result['updated_target_force_value']:.12e}\n")


if __name__ == "__main__":
    kernel = ForceBasisNodeKernel(target_text="learn")

    # Initial training pass on the seed records
    seed_forces = [item["force_input"] for item in kernel.basis]
    initial_result = kernel.step(seed_forces)
    print("Initial Seed Pass:")
    print(f"  Target ('learn') bigint : {ascii_to_bigint('learn')}")
    print(f"  Force Output            : {initial_result['force_output']:.12e}")
    print(f"  Feedback                : {initial_result['feedback']:.12e}")
    print(f"  Updated Target Force    : {initial_result['updated_target_force_value']:.12e}\n")

    # Launch interactive chat interface
    kernel.chat_interface()