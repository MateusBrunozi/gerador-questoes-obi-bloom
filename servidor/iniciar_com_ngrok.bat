@echo off
setlocal
title Gerador OBI - Streamlit + ngrok
cd /d "%~dp0"

echo ======================================================
echo   Gerador de Questoes OBI - acesso remoto via ngrok
echo ======================================================
echo.

REM --- Senha do PAINEL DE RESULTADOS (so o pesquisador). ---
REM A entrada do site NAO pede mais senha - pede um nome, que abre uma
REM sessao propria para cada participante. Esta senha aqui protege so os
REM paineis agregados (nome e comentario de todo mundo). Troque antes de
REM divulgar o link. Deixe em branco (set GERADOR_SENHA_ADMIN=) para
REM deixar os paineis abertos.
set GERADOR_SENHA_ADMIN=

REM --- Confere se o ngrok esta acessivel ---
where ngrok >nul 2>nul
if errorlevel 1 (
    echo [ERRO] ngrok nao encontrado no PATH.
    echo.
    echo   1. Baixe em https://ngrok.com/download
    echo   2. Extraia o ngrok.exe nesta pasta, ou adicione ao PATH
    echo   3. Rode uma vez:  ngrok config add-authtoken SEU_TOKEN
    echo.
    pause
    exit /b 1
)

echo [1/3] Confirme que o LM Studio esta rodando em http://localhost:1234
echo       com o modelo carregado e contexto de pelo menos 16384 tokens.
echo.
pause

echo [2/3] Subindo o Streamlit na porta 8501...
start "Streamlit - Gerador OBI" cmd /k "set GERADOR_SENHA_ADMIN=%GERADOR_SENHA_ADMIN%&& streamlit run app.py"

echo       aguardando o servidor iniciar...
timeout /t 10 /nobreak >nul

echo.
echo [3/3] Abrindo o tunel do ngrok...
echo.
echo   A URL publica aparece abaixo, na linha "Forwarding".
echo   Envie ESSA url para os participantes - eles so precisam digitar
echo   um nome para comecar, sem senha nenhuma.
echo.
echo   Painel de resultados (so seu): senha %GERADOR_SENHA_ADMIN%
echo.
echo   Na primeira visita o ngrok mostra uma pagina de aviso -
echo   basta clicar em "Visit Site".
echo.
echo   Feche esta janela para derrubar o tunel.
echo.

ngrok http 8501

endlocal
