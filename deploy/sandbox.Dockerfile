# The sealed room generated code runs in. Libraries are baked in because it has no network at run time.
FROM python:3.12-slim
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.16.0 \
 && pip install --no-cache-dir numpy==2.5.5 scipy==1.18.1 pandas==3.1.2 scikit-learn==1.10.0 'setuptools>=78.1.1' \
 && pip check && pip uninstall -y -q --root-user-action=ignore pip
USER 65534:65534
