import os
import sys
import threading
import time
import webview

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()

from django.core.wsgi import get_wsgi_application
from waitress import serve

application = get_wsgi_application()


def start_django():
    serve(
        application,
        host="127.0.0.1",
        port=8765,
        threads=8
    )


if __name__ == "__main__":

    server_thread = threading.Thread(
        target=start_django,
        daemon=True
    )

    server_thread.start()

    time.sleep(2)

    webview.create_window(
        "School Management System",
        "http://127.0.0.1:8765",
        width=1400,
        height=900,
        min_size=(1000, 650)
    )

    webview.start()