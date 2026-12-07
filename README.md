# Vision Detection

Inspect a circular area for foreign objects using a clean reference image and a
MindVision camera. The web dashboard shows live inspection and saved alarm
evidence. A Haiwell PLC can receive alarms over Modbus TCP.

## Setup

With Python installed, run one command from the project root.

```powershell
python setup.py
```

Setup installs `requirement.txt`, builds the dashboard, and checks the MindVision
SDK. On Windows, setup and the camera commands look in the project's `SDK\X64`
with 64-bit Python or `SDK` with 32-bit Python, then check the standard MindVision
installation if the matching local DLL is missing. If the PC needs the camera
driver or SDK, pass the original
[MindVision installer](https://www.mindvision.ltd/user-col.jsp?rname=Service-Support%2FSoftware-Download)
to the same command.

```powershell
python setup.py --camera-installer "C:\path\to\MindVision Camera Platform Setup.exe"
```

## Run

| Mode | Command |
| --- | --- |
| Web dashboard | `python vision_server.py` |
| Live camera with CLI preview | `python main.py --camera --show` |
| Offline inspection of `TestPic/` | `python main.py` |

Open the [local dashboard](http://127.0.0.1:8765), then select **Start inspection**.
To enable PLC output, add `--plc-config plc_config.json` to the dashboard or live
camera command. Use `--help` with either script to see all options. Press
**Ctrl+C** to stop, or **Q/Esc** in the CLI preview.

Live inspection confirms an alarm after three consecutive positive frames by
default. After three consecutive clear frames, use **Reset alarm** in the
dashboard or press **R** in the CLI preview to rearm. Alarm evidence is saved in
`TestPic/` and `Results/`. Offline inspection writes to `Results/` and can
overwrite earlier results with matching filenames.

## Tests and documentation

Run `python -B -m unittest discover -s tests -v` from the project root.

- [Dashboard controls and frontend development](UI/README.md)
- [Architecture and component guides](docs/README.md)
