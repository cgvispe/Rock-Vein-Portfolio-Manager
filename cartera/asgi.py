from . import alerts, jobs
from .web import create_app

app = create_app()
alerts.start()
jobs.keep_daily()
