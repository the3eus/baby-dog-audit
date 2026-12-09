@echo off
title BABY DOG AUDIT
REM Baby Dog Audit - inicia o programa no Windows (duplo clique).
REM NAO precisa ter Python instalado: na primeira vez baixa um Python portatil
REM oficial (pacote NuGet da python.org) para a pasta "python" e instala as
REM dependencias ali dentro. Nada e instalado no Windows; apagar a pasta remove tudo.
cd /d "%~dp0"
set PYTHONHOME=
set PYTHONPATH=
set PYTHONNOUSERSITE=1

if exist "python\python.exe" goto deps
echo Primeira vez: baixando Python portatil, cerca de 15 MB...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; if (Test-Path 'python') { Remove-Item -Recurse -Force 'python' }; Invoke-WebRequest -UseBasicParsing 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg' -OutFile 'python_tmp.zip'; Expand-Archive -Force 'python_tmp.zip' 'python_tmp'; Move-Item 'python_tmp\tools' 'python'; Remove-Item -Recurse -Force 'python_tmp.zip','python_tmp'"
if not exist "python\python.exe" goto erro_python

:deps
if exist "python\deps_ok.txt" goto run
echo Instalando dependencias, so na primeira vez. Pode levar alguns minutos...
python\python.exe -m pip install --disable-pip-version-check --no-warn-script-location -r requirements.txt
if errorlevel 1 goto erro_deps
echo ok> "python\deps_ok.txt"

:run
echo.
echo BABY DOG AUDIT - o navegador abre em http://localhost:8501
echo Para ENCERRAR o programa, feche esta janela.
python\python.exe -m streamlit run app\main.py
if errorlevel 1 pause
exit /b

:erro_python
echo.
echo Nao foi possivel baixar o Python. Verifique a internet e tente de novo.
pause
exit /b 1

:erro_deps
echo.
echo Falha ao instalar as dependencias. Verifique a internet e tente de novo.
pause
exit /b 1
