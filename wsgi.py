import sys, os

# PythonAnywhere 项目路径
PROJECT_HOME = '/home/ZuiWen/workspace'

if PROJECT_HOME not in sys.path:
    sys.path.insert(0, PROJECT_HOME)

os.chdir(PROJECT_HOME)

from app import app as application
