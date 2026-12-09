FROM apify/actor-python:3.12

COPY requirements.txt ./

RUN echo "Python version:" \
    && python3 --version \
    && pip install --no-cache-dir -r requirements.txt

COPY . ./

CMD ["python3", "-m", "src"]
