"""Prepare the Python environment, dashboard, and optional Windows camera."""

import argparse
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent


def prepare_camera(installer):
    if sys.platform != "win32":
        return

    from vision.camera.controller import find_sdk_directory

    sdk_directory = find_sdk_directory()
    if sdk_directory is None and installer is not None:
        print("Starting the MindVision installer...", flush=True)
        subprocess.run([str(installer)], cwd=installer.parent, check=True)
        sdk_directory = find_sdk_directory()
        if sdk_directory is None:
            raise RuntimeError("The MindVision SDK matching this Python installation was not found after setup.")

    if sdk_directory is None:
        print("Install MindVision SDK Manually from https://www.mindvision.ltd/Service-Support/Software-Download.html.")
        return

    with os.add_dll_directory(str(sdk_directory)):
        from vision.camera import mvsdk  # Loading the binding checks the native DLL.
    print(f"MindVision SDK loaded from the Windows installation ({sdk_directory}).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera-installer", type=Path, help="Path to the original MindVision Windows setup EXE")
    args = parser.parse_args()
    installer = args.camera_installer
    if installer is not None:
        installer = installer.resolve()
        if sys.platform != "win32" or installer.suffix.lower() != ".exe" or not installer.is_file():
            parser.error("--camera-installer must point to an existing Windows setup EXE")

    subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirement.txt")], check=True)

    from nodejs_wheel import node, npm

    node_path = node(["-p", "process.execPath"], return_completed_process=True,
                     capture_output=True, text=True, check=True).stdout.strip()
    build_env = os.environ.copy()
    build_env["PATH"] = str(Path(node_path).parent) + os.pathsep + build_env.get("PATH", "")
    pnpm = ["exec", "--yes", "--package=pnpm@10.34.3", "--", "pnpm", "--dir", str(ROOT / "UI")]
    for command in (["install", "--frozen-lockfile"], ["build"]):
        status = npm(pnpm + command, env=build_env)
        if status:
            return status

    prepare_camera(installer)
    print("Setup complete. Start the dashboard with python vision_server.py.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Setup failed: {error}")
