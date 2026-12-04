@echo off
rem 매출 전표기 - 폴더형 exe 만들기 (dist\SalesSlip\SalesSlip.exe)
rem 한 파일 exe 는 켤 때마다 압축을 풀어서 오래된 하드디스크 PC 에서는 늦게 켜질 수 있어요.
rem 폴더형은 압축을 풀지 않아서 더 빨리 켜져요. (폴더 전체를 같이 옮겨야 해요.)
python tools\make_logo.py
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onedir --windowed ^
  --name "SalesSlip" ^
  --icon assets\icon.ico ^
  --version-file version_info.txt ^
  --add-data "assets;assets" ^
  --collect-data hwpx ^
  --exclude-module pypdf --exclude-module pytest ^
  --exclude-module numpy --exclude-module pandas --exclude-module matplotlib ^
  main.py
echo.
echo Done: dist\SalesSlip\SalesSlip.exe
pause
