"""
WSGI config for chemnet_site project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "chemnet_site.settings")

application = get_wsgi_application()

# Load the study data now, in the process that starts the server, instead of
# in the first request each worker gets: loading takes longer than the host's
# limit on one request, and the workers then share one copy of the data. The
# chart responses are prepared here too (see networkviewer/preload.py).
import networkviewer.preload  # noqa: E402,F401
