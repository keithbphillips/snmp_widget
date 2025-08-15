Dim objShell, objFSO, strCommand, strPythonPath, objEnv, strAppDir

Set objShell = CreateObject("WScript.Shell")
Set objFSO = CreateObject("Scripting.FileSystemObject")

' HARDCODED PATH - This is the key for startup folder compatibility
strAppDir = "C:\Users\Yeyian PC\Windsurf_Workspaces\snmp-widget"

' Verify the directory exists
If Not objFSO.FolderExists(strAppDir) Then
    MsgBox "SNMP App directory not found: " & strAppDir, vbCritical, "Startup Error"
    WScript.Quit
End If

' Change to the app directory
objShell.CurrentDirectory = strAppDir

' Get environment and current PATH
Set objEnv = objShell.Environment("Process")
strCurrentPath = objEnv("PATH")

' Set up paths
strPythonPath = strAppDir & "\.venv\Scripts\pythonw.exe"
strVenvScripts = strAppDir & "\.venv\Scripts"
strAppFile = strAppDir & "\snmp_tray_silent.pyw"

' Verify files exist
If Not objFSO.FileExists(strPythonPath) Then
    MsgBox "Python executable not found: " & strPythonPath, vbCritical, "Startup Error"
    WScript.Quit
End If

If Not objFSO.FileExists(strAppFile) Then
    MsgBox "Application file not found: " & strAppFile, vbCritical, "Startup Error"  
    WScript.Quit
End If

' Set environment variables for the virtual environment
objEnv("PATH") = strVenvScripts & ";" & strCurrentPath
objEnv("VIRTUAL_ENV") = strAppDir & "\.venv"
objEnv("PYTHONPATH") = strAppDir

' Build command with full paths
strCommand = """" & strPythonPath & """ """ & strAppFile & """"

' Add a small delay to ensure Windows is fully loaded
WScript.Sleep(3000)

' Run the application
objShell.Run strCommand, 0, False