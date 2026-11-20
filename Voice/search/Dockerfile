FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py area.py catalogue.py colours.py convert.py dataprocess.py download.py emodnet.py fetch.py geoprocess.py geoserver.py group.py matching.py measure.py picture.py plan.py refused.py ./

EXPOSE 8090

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8090"]
