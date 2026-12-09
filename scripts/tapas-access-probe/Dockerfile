# A stand-in app for the local Tapas twin (scripts/tapas_access_probe.py): listens on 8200 and logs what it can reach in
# the cluster (Nova's pod, by address). Not Nova; never published.
FROM python:3.12-slim
COPY access.py /opt/access.py
EXPOSE 8200
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "/opt/access.py"]
