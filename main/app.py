import sys
import os
import boto3
import json
from datetime import datetime
import logging
from dotenv import load_dotenv

# Set up logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Add module directory to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), 'module')))
from auth import token_manager
from objects import HALAXY_OBJECTS
from sync import HalaxySync

# Load environment variables
load_dotenv()

S3_BUCKET = os.getenv("S3_BUCKET")
S3_KEY_PREFIX = os.getenv("S3_KEY_PREFIX", "halaxy-data/")
AWS_REGION = os.getenv("AWS_REGION", "ap-southeast-2")
DYNAMODB_TABLE = os.getenv("DYNAMODB_TABLE", "halaxy_sync_timestamp")

def handler(event, context):
    """
    AWS Lambda function handler for syncing Halaxy data.
    
    Args:
        event (dict): The event dict from EventBridge containing parameters
        context (object): Lambda context object
        
    Returns:
        dict: Response containing sync results
    """
    logger.info(f"Received event: {json.dumps(event)}")
    
    # Extract parameters from the event
    resource_types = event.get('resource_types', [])
    max_pages = event.get('max_pages')
    start_page = event.get('start_page', 1)
    page_size = event.get('page_size', 100)
    query_params = event.get('query_params', {})
    dry_run = event.get('dry_run', False)  # New parameter for dry run mode
    
    # Validate resource types
    if not resource_types:
        logger.error("No resource types specified")
        return {
            'statusCode': 400,
            'body': 'No resource types specified'
        }
    
    # Validate resource types against known objects
    invalid_types = [rt for rt in resource_types if rt not in HALAXY_OBJECTS]
    if invalid_types:
        logger.error(f"Invalid resource types: {', '.join(invalid_types)}")
        return {
            'statusCode': 400,
            'body': f"Invalid resource types: {', '.join(invalid_types)}"
        }
    
    # Log if dry run is enabled
    if dry_run:
        logger.info("DRY RUN MODE ENABLED - No data will be uploaded to S3 or timestamps updated in DynamoDB")
    
    # Initialize sync client
    sync = HalaxySync(S3_BUCKET, S3_KEY_PREFIX, DYNAMODB_TABLE, page_size, dry_run=dry_run)
    
    results = {}
    total_records = 0
    
    # Process each resource type
    for resource_type in resource_types:
        logger.info(f"Starting sync for {resource_type}")
        records = sync.sync_resource(
            resource_type, 
            max_pages=max_pages, 
            page=start_page,
            query_params=query_params
        )
        results[resource_type] = records
        total_records += records
    
    logger.info(f"Sync completed. Total records processed: {total_records}")
    
    return {
        'statusCode': 200,
        'body': {
            'timestamp': datetime.now().isoformat(),
            'total_records': total_records,
            'dry_run': dry_run,
            'results': results
        }
    }