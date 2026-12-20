# Laptop commands

Run in PowerShell from the repository root after [setup](SETUP.md).

~~~powershell
Set-Location .\marga-darshi
$Python = ".\.venv\Scripts\python.exe"
& $Python -m unittest discover -s tests
& $Python app.py --driver sim --mock-llm --skip-audio-cache --no-ssl
~~~

Stop the server with Ctrl+C before switching modes. Check the Pi address with
hostname -I on the Pi. The following starts a dry run from the same app folder.

~~~powershell
$PiIP = Read-Host "Pi IP address"
ssh "pi@$PiIP" "python3 --version"
scp .\pi_gpio_bridge.py "pi@$($PiIP):pi_gpio_bridge.py"
& $Python app.py --driver ssh-gpio --pi-ssh "pi@$PiIP" --mock-llm --skip-audio-cache --no-ssl
~~~

Open http://127.0.0.1:5000 or http://127.0.0.1:5000/map-builder.
Use --port 5005 if port 5000 is busy. See [setup](SETUP.md) for audio,
phone access and the separate live motor option.
