# A stand-in app for the local Tapas twin (scripts/tapas-local.sh probe): listens on 8200, and logs every 20 s what
# it can reach (the laptop Mongo and S3, docs/tapas-laptop.md). Not Nova; never published.
FROM python:3.12-slim
RUN pip install --no-cache-dir pymongo==4.10.1
COPY probe.py /opt/probe.py
EXPOSE 8200
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "/opt/probe.py"]
