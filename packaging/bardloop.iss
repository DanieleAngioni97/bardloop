; Installer di Bardloop per Windows (Inno Setup 6): per utente, senza richiesta di amministratore.
;
; Si compila in CI, dopo PyInstaller, con i valori sulla riga di comando:
;   ISCC /DAppVersion=<versione> /DSourceDir=dist\Bardloop /DOutputDir=dist ^
;        /DWebView2Setup=build\MicrosoftEdgeWebview2Setup.exe packaging\bardloop.iss
; La versione sta solo in pyproject.toml: qui non si scrive.
;
; L'AppId è fisso: un'installazione nuova va sopra la vecchia, che l'aggiornamento automatico
; lancia con /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS.
; Schede, playlist e impostazioni stanno nelle cartelle dell'utente, fuori dall'app: la
; disinstallazione non le tocca.

#ifndef AppVersion
#error Manca /DAppVersion=<versione di pyproject.toml>
#endif
#ifndef SourceDir
#error Manca /DSourceDir=<cartella di PyInstaller, dist\Bardloop>
#endif
#ifndef OutputDir
#error Manca /DOutputDir=<dove scrivere Bardloop-windows-setup.exe>
#endif
#ifndef WebView2Setup
#error Manca /DWebView2Setup=<MicrosoftEdgeWebview2Setup.exe, il bootstrapper di Microsoft>
#endif
; le informazioni di versione dell'exe vogliono quattro numeri: 0.1.0 diventa 0.1.0.0
#ifndef AppVersionNumeric
#define AppVersionNumeric AppVersion + ".0"
#endif

#define AppName "Bardloop"
#define AppExe "Bardloop.exe"

[Setup]
AppId={{6F1B0C52-3D8A-4E47-9B6C-2A5E7D91C4F8}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Daniele Angioni
AppPublisherURL=https://github.com/DanieleAngioni97/bardloop
AppSupportURL=https://github.com/DanieleAngioni97/bardloop/issues
VersionInfoVersion={#AppVersionNumeric}
VersionInfoDescription=Installazione di {#AppName}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
SetupIconFile=Bardloop.ico
OutputDir={#OutputDir}
OutputBaseFilename=Bardloop-windows-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
; la prima lingua è quella di chi non ha il sistema né in italiano né in inglese. La traduzione
; italiana c'è nelle versioni recenti di Inno Setup; senza, l'installer resta in inglese
Name: "english"; MessagesFile: "compiler:Default.isl"
#if FileExists(CompilerPath + "Languages\Italian.isl")
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"
#endif

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; il bootstrapper di WebView2 viaggia dentro l'installer (1,8 MB) e si esegue solo se serve
Source: "{#WebView2Setup}"; DestDir: "{tmp}"; DestName: "MicrosoftEdgeWebview2Setup.exe"; Flags: deleteafterinstall; Check: NeedsWebView2

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "{code:WebView2Message}"; Flags: waituntilterminated; Check: NeedsWebView2
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
; l'aggiornamento automatico lancia Setup in silenzio con /RELAUNCH: l'app riparte da sola.
; Niente skipifsilent, che farebbe saltare la voce in silenzio; niente postinstall (non è una scelta)
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: ShouldRelaunch

[Code]
const
  // Evergreen WebView2 Runtime: la chiave `pv` con la versione, come dice la documentazione Microsoft
  WebView2Key = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasWebView2Version(RootKey: Integer): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(RootKey, WebView2Key, 'pv', Version)
    and (Version <> '') and (Version <> '0.0.0.0');
end;

// Windows 11 e molti Windows 10 hanno già WebView2: senza, l'app non potrebbe aprire la finestra.
// Si guarda la vista a 32 bit di HKLM (WOW6432Node) e l'installazione per utente in HKCU.
function NeedsWebView2: Boolean;
begin
  Result := not (HasWebView2Version(HKLM32) or HasWebView2Version(HKCU));
end;

function WebView2Message(Param: String): String;
begin
  if ActiveLanguage = 'italian' then
    Result := 'Installo il componente WebView2 di Microsoft, necessario alla finestra di Bardloop...'
  else
    Result := 'Installing Microsoft WebView2, needed for the Bardloop window...';
end;

// Vero solo per l'aggiornamento automatico: Setup in silenzio e /RELAUNCH sulla riga di comando.
// Un'installazione silenziosa a mano (/VERYSILENT da sola) non apre l'app.
function ShouldRelaunch: Boolean;
var
  I: Integer;
begin
  Result := False;
  if not WizardSilent then
    Exit;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/RELAUNCH') = 0 then
    begin
      Result := True;
      Exit;
    end;
end;
