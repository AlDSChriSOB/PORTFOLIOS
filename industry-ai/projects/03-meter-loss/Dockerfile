FROM python:3.12-slim
WORKDIR /app
COPY workplace/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY workplace/workplace /app/workplace
COPY workplace/web /app/web
COPY projects/03-meter-loss/data /app/project/data
COPY projects/03-meter-loss/project.json /app/project/project.json
ENV APP_KIND=meter APP_ROOT=/app/project
EXPOSE 8000
CMD ["uvicorn","workplace.api:app","--host","0.0.0.0","--port","8000"]
