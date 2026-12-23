# The sealed room generated code runs in. Libraries are baked in because it has no network at run time.
FROM python:3.12-slim
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch \
 && pip install --no-cache-dir numpy scipy pandas scikit-learn
USER 65534:65534
