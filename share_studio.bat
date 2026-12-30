@echo off
cd /d D:\AI_Media_Studio
set HF_HOME=D:\AI_Media_Studio\cache\hf
set HF_HUB_CACHE=D:\AI_Media_Studio\cache\hf\hub
set TORCH_HOME=D:\AI_Media_Studio\cache\torch
set PIP_CACHE_DIR=D:\AI_Media_Studio\cache\pip
set TEMP=D:\AI_Media_Studio\cache\tmp
set TMP=D:\AI_Media_Studio\cache\tmp
D:\AI_Media_Studio\.venv\Scripts\python.exe D:\AI_Media_Studio\launch.py --share
pause
