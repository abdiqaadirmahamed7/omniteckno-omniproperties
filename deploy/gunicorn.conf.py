"""Small single-VPS Gunicorn settings for the OmniProperties WSGI app."""

bind = "127.0.0.1:8000"
workers = 2
worker_class = "sync"
timeout = 60
graceful_timeout = 30
keepalive = 5
max_requests = 1000
max_requests_jitter = 100

accesslog = "-"
errorlog = "-"
loglevel = "info"
capture_output = True
forwarded_allow_ips = "127.0.0.1"
proc_name = "omniteckno-gunicorn"
