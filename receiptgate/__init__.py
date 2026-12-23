"""ReceiptGate — deterministic evidence checks for completion claims."""
from .gate import evaluate, default_policy

__version__ = "0.1.0"
__all__ = ["evaluate", "default_policy"]
