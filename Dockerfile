FROM python:3.15-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 1000 ereon
WORKDIR /app
COPY gateway ./gateway
COPY apps ./apps
COPY registry ./registry
COPY contracts ./contracts
COPY schemas ./schemas
COPY manifest ./manifest
COPY llms.txt ./llms.txt
USER ereon
EXPOSE 8085
CMD ["python3", "-m", "gateway.cli", "serve", "--host", "0.0.0.0", "--port", "8085"]
