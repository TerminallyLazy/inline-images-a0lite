"""Install the image decoder in the Python environment running A0 Lite."""

import subprocess
import sys

if __name__ == "__main__":
    subprocess.run(["uv", "pip", "install", "--python", sys.executable, "Pillow>=10.3"], check=True)
