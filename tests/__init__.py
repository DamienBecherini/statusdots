"""The tests never touch the files of a statusdots running on this machine: the fixed folder of the service
(location.json, which says where the data is, and the log: %LOCALAPPDATA%\\supervision on Windows,
$STATE_DIRECTORY on Linux) points to a throwaway folder, set here before statusdots is imported."""
import atexit
import os
import shutil
import tempfile

_FIXED = tempfile.mkdtemp(prefix="statusdots-tests-")
os.environ["LOCALAPPDATA"] = _FIXED
os.environ["STATE_DIRECTORY"] = os.path.join(_FIXED, "supervision")
atexit.register(shutil.rmtree, _FIXED, True)
