@echo off
rem 매출 전표기 - exe 만들기 (한 파일: dist\SalesSlip.exe)
rem .github\workflows\build-windows.yml 과 같은 옵션을 써요. 바꿀 때는 둘 다 바꾸세요.
python tools\make_logo.py
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed ^
  --name "SalesSlip" ^
  --icon assets\icon.ico ^
  --version-file version_info.txt ^
  --add-data "assets;assets" ^
  --collect-data hwpx ^
  --exclude-module pypdf --exclude-module pytest ^
  --exclude-module numpy --exclude-module pandas --exclude-module matplotlib ^
  main.py
echo.
echo Done: dist\SalesSlip.exe
pause
