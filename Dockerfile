FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Bake the tokenizer file into the image so runs don't download it.
ENV TIKTOKEN_CACHE_DIR=/opt/tiktoken
RUN python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"

COPY . .

# Runs once and exits. Scheduling is handled by GitHub Actions.
CMD ["python", "main.py"]
