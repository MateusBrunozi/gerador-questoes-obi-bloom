@echo off
title Servidor Streamlit - Gerador OBI (agosto)
echo ======================================================
echo   Gerador de Questoes OBI - versao agosto
echo   Objetivos Educacionais + Taxonomia de Bloom
echo ======================================================
echo.
echo   Lembre-se de deixar o LM Studio rodando em
echo   http://localhost:1234 com o contexto do modelo
echo   configurado em pelo menos 16384 tokens.
echo.
cd /d "%~dp0"
streamlit run app.py
pause
