; 매출 전표기 설치 프로그램 (Inno Setup 6). .github/workflows/build-windows.yml 이 만들어요.
; 집에서 만들 때: build.bat 으로 dist\SalesSlip.exe 를 만든 뒤
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
; Version must match version_info.txt (tests/test_installer.py checks it).
#define AppVer "1.1.0"

[Setup]
AppId={{6C2F4E1A-8B3D-4F7A-9E25-5A1D0C7B3E94}
AppName=매출 전표기
AppVersion={#AppVer}
AppVerName=매출 전표기 {#AppVer}
AppPublisher=Jinix
AppCopyright=© 2026 Jinix
VersionInfoCompany=Jinix
VersionInfoDescription=매출 전표기 설치
VersionInfoProductName=매출 전표기
VersionInfoVersion={#AppVer}.0
; No administrator needed (school PCs): installs for this user in
; %LOCALAPPDATA%\Programs\SalesSlip, where the app may write its data folder.
PrivilegesRequired=lowest
DefaultDirName={autopf}\SalesSlip
DefaultGroupName=매출 전표기
DisableProgramGroupPage=yes
UninstallDisplayName=매출 전표기
UninstallDisplayIcon={app}\SalesSlip.exe
SetupIconFile=assets\icon.ico
OutputDir=dist
OutputBaseFilename=SalesSlip_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
#ifdef KOREAN
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
#else
Name: "english"; MessagesFile: "compiler:Default.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "바탕 화면에 바로 가기 만들기"; GroupDescription: "바로 가기:"

[Files]
Source: "dist\SalesSlip.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\매출 전표기"; Filename: "{app}\SalesSlip.exe"
Name: "{autodesktop}\매출 전표기"; Filename: "{app}\SalesSlip.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SalesSlip.exe"; Description: "매출 전표기 바로 실행하기"; Flags: nowait postinstall skipifsilent

; The data folder ({app}\data: sales, backups) is made by the app, so the
; uninstaller leaves it alone and no sale is ever lost.
