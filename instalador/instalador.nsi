; Instalador de Talento Humano. Se construye con construir.sh. Trae Python y las librerías: no necesita internet.
Unicode true
!include MUI2.nsh
!include x64.nsh
!include WinVer.nsh
!include FileFunc.nsh
!include LogicLib.nsh

!define NOMBRE "Talento Humano"
!define CLAVE "Software\Microsoft\Windows\CurrentVersion\Uninstall\TalentoHumano"
Name "${NOMBRE}"
OutFile "${SALIDA}"
InstallDir "C:\TalentoHumano"
RequestExecutionLevel admin
SetCompressor /SOLID lzma
BrandingText "${NOMBRE}, versión ${VERSION}"
VIProductVersion "${VERSION}.0.0.0"
VIAddVersionKey "ProductName" "${NOMBRE}"
VIAddVersionKey "FileDescription" "Instalador de ${NOMBRE}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" ""

Var PY
Var NUEVA

!define MUI_ICON "icono.ico"
!define MUI_UNICON "icono.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "bienvenida.bmp"
!define MUI_WELCOMEPAGE_TITLE "Instalar ${NOMBRE}"
!define MUI_WELCOMEPAGE_TEXT "Este programa se instala solo en el equipo que hará de servidor. Las demás personas entran con su navegador.$\r$\n$\r$\nTrae todo lo necesario y no usa internet. Si ya está instalado, lo actualiza: hace un respaldo y conserva los datos.$\r$\n$\r$\nAntes de seguir, cierra la ventana del servidor si está abierta."
!define MUI_COMPONENTSPAGE_NODESC
!define MUI_FINISHPAGE_TITLE "${NOMBRE} quedó instalado"
!define MUI_FINISHPAGE_TEXT "Abre «Servidor de Talento Humano» y deja su ventana abierta. Después usa «Entrar a Talento Humano».$\r$\n$\r$\nPara que entren otros equipos, sigue el manual de instalación."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Abrir el servidor ahora"
!define MUI_FINISHPAGE_RUN_FUNCTION AbrirServidor
!define MUI_FINISHPAGE_SHOWREADME
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Ver los manuales"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION AbrirManuales
!insertmacro MUI_PAGE_WELCOME
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE RevisarCarpeta
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

; explorer.exe abre con los permisos normales de la persona, no con los de administrador del instalador.
Function AbrirServidor
  Exec '"$WINDIR\explorer.exe" "$INSTDIR\iniciar.bat"'
FunctionEnd
Function AbrirManuales
  Exec '"$WINDIR\explorer.exe" "$INSTDIR\manuales"'
FunctionEnd

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "Se necesita Windows 10 u 11, de 64 bits." /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
  ReadRegStr $0 HKLM "${CLAVE}" "InstallLocation"
  ${If} $0 != ""
    StrCpy $INSTDIR $0
  ${EndIf}
FunctionEnd

; La instalación cambia los permisos de la carpeta: nunca debe caer sobre una carpeta con otras cosas.
Function CarpetaSirve
  StrCpy $1 ""
  ${If} ${FileExists} "$INSTDIR\*.*"
  ${AndIfNot} ${FileExists} "$INSTDIR\app.py"
  ${AndIfNot} ${FileExists} "$INSTDIR\datos\talento.db"
    ${DirState} "$INSTDIR" $0
    ${If} $0 == 1
      StrCpy $1 "Esa carpeta ya tiene otros archivos. Elige una vacía o una nueva, por ejemplo C:\TalentoHumano."
    ${EndIf}
  ${EndIf}
  StrLen $0 "$INSTDIR"
  ${If} $0 < 4
    StrCpy $1 "Elige una carpeta, no el disco completo. Por ejemplo C:\TalentoHumano."
  ${EndIf}
FunctionEnd
Function RevisarCarpeta
  Call CarpetaSirve
  ${If} $1 != ""
    MessageBox MB_ICONEXCLAMATION "$1"
    Abort
  ${EndIf}
FunctionEnd

; Mientras el servidor está abierto, Windows no deja escribir en su python.exe.
!macro SIN_ABRIR UN
Function ${UN}SinAbrir
  ${If} ${FileExists} "$INSTDIR\python\python.exe"
    ClearErrors
    FileOpen $0 "$INSTDIR\python\python.exe" a
    ${If} ${Errors}
      MessageBox MB_ICONEXCLAMATION "La aplicación está abierta. Cierra la ventana «Servidor de Talento Humano» y repite." /SD IDOK
      SetErrorLevel 2
      Abort "La aplicación está abierta. No se cambió nada."
    ${EndIf}
    FileClose $0
  ${EndIf}
FunctionEnd
!macroend
!insertmacro SIN_ABRIR ""
!insertmacro SIN_ABRIR "un."

Section "Aplicación" SecApp
  SectionIn RO
  SetRegView 64
  SetShellVarContext all
  Call CarpetaSirve
  ${If} $1 != ""
    SetErrorLevel 2
    Abort "$1"
  ${EndIf}
  Call SinAbrir
  SetOutPath "$INSTDIR"
  StrCpy $NUEVA "1"
  ${If} ${FileExists} "$INSTDIR\datos\talento.db"
    StrCpy $NUEVA "0"
    StrCpy $PY "$INSTDIR\python\python.exe"
    ${IfNot} ${FileExists} "$PY"
      StrCpy $PY "$INSTDIR\entorno\Scripts\python.exe"
    ${EndIf}
    ${If} ${FileExists} "$PY"
    ${AndIf} ${FileExists} "$INSTDIR\app.py"
      DetailPrint "Respaldo de los datos antes de actualizar"
      nsExec::ExecToLog '"$PY" app.py respaldo respaldos'
      Pop $0
      ${If} $0 != "0"
        SetErrorLevel 2
        Abort "No se pudo hacer el respaldo. No se cambió nada."
      ${EndIf}
    ${EndIf}
  ${EndIf}
  RMDir /r "$INSTDIR\web"
  RMDir /r "$INSTDIR\templates"
  RMDir /r "$INSTDIR\static"
  RMDir /r "$INSTDIR\manuales"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\__pycache__"
  File /r "carga\*.*"

  DetailPrint "Permisos de la carpeta"
  InitPluginsDir
  File "/oname=$PLUGINSDIR\permisos.py" "permisos.py"
  nsExec::ExecToLog '"$INSTDIR\python\python.exe" "$PLUGINSDIR\permisos.py" "$INSTDIR"'
  Pop $0
  ${If} $0 != "0"
    MessageBox MB_ICONEXCLAMATION "No se pudieron limitar los permisos de la carpeta. La aplicación funciona, pero cualquier persona que use este equipo podría ver los datos." /SD IDOK
  ${EndIf}

  CreateDirectory "$SMPROGRAMS\${NOMBRE}"
  CreateShortcut "$SMPROGRAMS\${NOMBRE}\Servidor de Talento Humano.lnk" "$INSTDIR\iniciar.bat" "" "$INSTDIR\icono.ico"
  CreateShortcut "$SMPROGRAMS\${NOMBRE}\Entrar a Talento Humano.lnk" "$INSTDIR\abrir.bat" "" "$INSTDIR\icono.ico" 0 SW_SHOWMINIMIZED
  CreateShortcut "$SMPROGRAMS\${NOMBRE}\Permitir otros equipos.lnk" "$INSTDIR\activar-red.bat"
  CreateShortcut "$SMPROGRAMS\${NOMBRE}\Permitir acceso por VPN.lnk" "$INSTDIR\activar-vpn.bat"
  CreateShortcut "$SMPROGRAMS\${NOMBRE}\Hacer copia de respaldo.lnk" "$INSTDIR\respaldo.bat"
  CreateShortcut "$SMPROGRAMS\${NOMBRE}\Recuperar una clave.lnk" "$INSTDIR\clave-nueva.bat"
  CreateShortcut "$SMPROGRAMS\${NOMBRE}\Llevar los datos a otro servidor.lnk" "$INSTDIR\llevar-datos.bat"
  CreateShortcut "$SMPROGRAMS\${NOMBRE}\Recibir los datos de otro servidor.lnk" "$INSTDIR\recibir-datos.bat"
  CreateShortcut "$SMPROGRAMS\${NOMBRE}\Manuales.lnk" "$INSTDIR\manuales"

  WriteUninstaller "$INSTDIR\desinstalar.exe"
  WriteRegStr HKLM "${CLAVE}" "DisplayName" "${NOMBRE}"
  WriteRegStr HKLM "${CLAVE}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${CLAVE}" "DisplayIcon" "$INSTDIR\icono.ico"
  WriteRegStr HKLM "${CLAVE}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${CLAVE}" "UninstallString" '"$INSTDIR\desinstalar.exe"'
  WriteRegDWORD HKLM "${CLAVE}" "NoModify" 1
  WriteRegDWORD HKLM "${CLAVE}" "NoRepair" 1

  ${If} $NUEVA == "0"
    DetailPrint "Actualizar la base de datos"
    nsExec::ExecToLog '"$INSTDIR\python\python.exe" app.py preparar'
    Pop $0
    ${If} $0 != "0"
      SetErrorLevel 2
      Abort "No se pudo actualizar la base. Hay una copia en la carpeta respaldos."
    ${EndIf}
  ${ElseIfNot} ${Silent}
    DetailPrint "Claves temporales: anótalas en la ventana que se abrió"
    ExecWait '"$SYSDIR\cmd.exe" /c ""$INSTDIR\primera-vez.bat""'
  ${EndIf}
SectionEnd

Section "Acceso en el escritorio" SecEscritorio
  SetShellVarContext all
  SetOutPath "$INSTDIR"
  CreateShortcut "$DESKTOP\Servidor de Talento Humano.lnk" "$INSTDIR\iniciar.bat" "" "$INSTDIR\icono.ico"
  CreateShortcut "$DESKTOP\Entrar a Talento Humano.lnk" "$INSTDIR\abrir.bat" "" "$INSTDIR\icono.ico" 0 SW_SHOWMINIMIZED
SectionEnd

Section "Abrir el servidor al iniciar sesión en Windows" SecInicio
  SetShellVarContext all
  SetOutPath "$INSTDIR"
  CreateShortcut "$SMSTARTUP\Servidor de Talento Humano.lnk" "$INSTDIR\iniciar.bat" "" "$INSTDIR\icono.ico" 0 SW_SHOWMINIMIZED
SectionEnd

Section "Uninstall"
  SetRegView 64
  SetShellVarContext all
  Call un.SinAbrir
  SetOutPath "$TEMP"
  RMDir /r "$INSTDIR\web"
  RMDir /r "$INSTDIR\templates"
  RMDir /r "$INSTDIR\static"
  RMDir /r "$INSTDIR\manuales"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\__pycache__"
  !include "borrar.nsh"
  Delete "$INSTDIR\desinstalar.exe"
  RMDir "$INSTDIR"
  RMDir /r "$SMPROGRAMS\${NOMBRE}"
  Delete "$DESKTOP\Servidor de Talento Humano.lnk"
  Delete "$DESKTOP\Entrar a Talento Humano.lnk"
  Delete "$SMSTARTUP\Servidor de Talento Humano.lnk"
  nsExec::Exec 'netsh advfirewall firewall delete rule name="Seleccion de personal"'
  Pop $0
  nsExec::Exec 'netsh advfirewall firewall delete rule name="Seleccion de personal VPN"'
  Pop $0
  DeleteRegKey HKLM "${CLAVE}"
  ${If} ${FileExists} "$INSTDIR\datos\*.*"
    MessageBox MB_ICONINFORMATION "La aplicación se quitó. Los datos y los respaldos siguen en $INSTDIR. Bórralos a mano solo si ya no los necesitas." /SD IDOK
  ${EndIf}
SectionEnd
