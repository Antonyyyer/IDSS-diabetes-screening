@echo off
cd /d C:\Users\11274\Desktop\IDSS\backend
set FLASK_APP=app.py
C:\Users\11274\.workbuddy\binaries\python\versions\3.13.12\python.exe -c "from app import app; app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False)" > C:\Users\11274\Desktop\IDSS\server.log 2>&1
