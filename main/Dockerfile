FROM public.ecr.aws/lambda/python:3.13

# Copy requirements and install dependencies
COPY halaxy-sync/requirements.txt ${LAMBDA_TASK_ROOT}
RUN pip install --no-cache-dir -r requirements.txt

# Copy function code
COPY main/app.py ${LAMBDA_TASK_ROOT}
COPY module/ ${LAMBDA_TASK_ROOT}/module

# Set the CMD to your handler
CMD [ "app.handler" ]