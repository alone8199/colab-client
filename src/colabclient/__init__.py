"""colab-client — headless Google Colab client (import name: colabclient)."""

__version__ = "1.1.0"

from .client import ColabClient
from .config import Config, detect_proxy

__all__ = ["ColabClient", "Config", "detect_proxy", "__version__"]
