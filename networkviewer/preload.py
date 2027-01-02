"""Everything the web app loads before it serves anyone.

Import this from the WSGI file (after ``get_wsgi_application()``):

    import networkviewer.preload

uWSGI then loads the data once, in the process that starts the server, and
its workers share that copy. It also computes the Data Charts and Funding
Table responses here, so the first visitor after a reload gets them at once
instead of waiting while a worker counts every study, and hands memory the
start-up no longer needs back to the system: PythonAnywhere stops a process
that uses more than 3 GB.
"""

import logging
import time

from networkviewer import network_functions  # noqa: F401  (loads the data)
from networkviewer.utils.memory import release_memory

logger = logging.getLogger(__name__)

# The requests the Data Charts and Funding Table pages make when they open.
PRIMED_PATHS = (
    ('FundingSourceStatsAPI', '/api/funding-stats/'),
    ('FundingInsightsAPI', '/api/funding-insights/'),
    ('FunderFamiliesAPI', '/api/funder-families/'),
    ('IndustryTiesAPI', '/api/industry-ties/'),
    ('FundingTableAPI', '/api/funding-table/'),
    ('DataInfoAPI', '/api/data-info/'),
)


def prime_api_caches():
    """Answer each chart request once, so the views keep their results for later visitors."""
    from django.conf import settings
    from django.test import RequestFactory

    from networkviewer import api_views

    hosts = [host for host in getattr(settings, 'ALLOWED_HOSTS', []) if host and '*' not in host]
    factory = RequestFactory(SERVER_NAME=hosts[0] if hosts else 'localhost')
    for view_name, path in PRIMED_PATHS:
        started = time.time()
        try:
            response = getattr(api_views, view_name).as_view()(factory.get(path))
            status = getattr(response, 'status_code', '?')
        except Exception:  # a chart that fails here still gets its own error in a request
            logger.exception('Could not prepare %s', path)
            status = 'error'
        print(f'Prepared {path} ({status}) in {time.time() - started:.1f} s', flush=True)


prime_api_caches()
release_memory()
