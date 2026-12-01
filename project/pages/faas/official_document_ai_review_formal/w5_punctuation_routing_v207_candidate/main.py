import os
import sys


_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# CHFAAS loads the entrypoint with importlib and does not guarantee that the
# unpacked code directory is present on sys.path. Keep sibling modules in the
# deployment package importable before loading the v97 review core.
if _BASE_DIR not in sys.path:
    sys.path.insert(0, _BASE_DIR)

# The formal package must not inherit a stale test-function path/profile from
# the CHFAAS environment. The config is shipped beside this entrypoint, so
# always resolve it to an absolute path inside the active deployment.
os.environ["YIDA_ENV_PROFILE"] = "formal"
os.environ["YIDA_RUNTIME_CONFIG_PATH"] = os.path.join(
    _BASE_DIR, "formal-runtime-config.json"
)
os.environ.setdefault("YIDA_WRITE_ENABLED", "false")
os.environ.setdefault("DINGTALK_NOTIFY_ENABLED", "false")

from review_core import main  # noqa: E402,F401
