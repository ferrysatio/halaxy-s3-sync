import json
import boto3
import requests
from datetime import datetime, timezone
from urllib.parse import urljoin

from auth import token_manager

from boto3.dynamodb.conditions import Key

BASE_URL = "https://au-api.halaxy.com"

class HalaxySync:
    """Class to handle syncing data from Halaxy API to S3."""
    
    def __init__(self, s3_bucket, s3_key_prefix, dynamodb_table, page_size=100, dry_run=False):
        """Initialize the HalaxySync class.
        
        Args:
            s3_bucket (str): S3 bucket name
            s3_key_prefix (str): S3 key prefix
            dynamodb_table (str): DynamoDB table name for tracking sync timestamps
            page_size (int, optional): Number of records per page. Defaults to 100.
            dry_run (bool, optional): If True, don't upload data or update timestamps. Defaults to False.
        """
        self.s3_bucket = s3_bucket
        self.s3_key_prefix = s3_key_prefix
        self.page_size = page_size
        self.dry_run = dry_run
        self.s3_client = boto3.client("s3")

        self.dynamodb_table = dynamodb_table
        self.dynamodb = boto3.resource("dynamodb")
        self.sync_table = self.dynamodb.Table(dynamodb_table)
    
    def fetch_resources(self, resource_type, page=1, query_params=None):
        """Fetch resources from Halaxy API.
        
        Args:
            resource_type (str): Type of resource to fetch
            page (int, optional): Page number. Defaults to 1.
            query_params (dict, optional): Additional query parameters to include.
            
        Returns:
            dict: API response
        """
        # Start with the basic URL parameters
        url_params = f"page={page}&_count={self.page_size}"

        # Check if this is an incremental sync (using _lastUpdated)
        is_incremental_sync = query_params is not None and '_lastUpdated' in query_params

        # Add any additional query parameters
        if query_params and isinstance(query_params, dict):
            for key, value in query_params.items():
                if key == '_lastUpdated':
                    last_sync = self.get_last_sync_timestamp(resource_type)
                    if last_sync:
                        url_params += f"&{key}=gt{last_sync}"
                else:
                    url_params += f"&{key}={value}"

        url = f"/main/{resource_type}?{url_params}"
        print(f"URL: {url}")
        headers = {
            "Accept": "application/fhir+json",
            "Authorization": f"Bearer {token_manager.get_token()}"
        }
        
        try:
            # Record the sync timestamp before API request ONLY if not an incremental sync
            # and not in dry run mode
            if not is_incremental_sync and not self.dry_run:
                self.record_sync_timestamp(resource_type)
                print(f"Recorded sync timestamp for {resource_type} (non-incremental sync)")
            elif not is_incremental_sync and self.dry_run:
                print(f"DRY RUN: Would have recorded sync timestamp for {resource_type} (non-incremental sync)")

            response = requests.get(urljoin(BASE_URL, url), headers=headers)
            if response.status_code == 401:  # Token expired
                print("Token expired. Regenerating...")
                headers["Authorization"] = f"Bearer {token_manager.get_token()}"
                response = requests.get(urljoin(BASE_URL, url), headers=headers)
            
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"Error fetching {resource_type}: {str(e)}")
            return None
        
    def record_sync_timestamp(self, resource_type):
        """Record the timestamp of the last API request for a resource type.
        
        Args:
            resource_type (str): Type of resource being synced
            
        Returns:
            bool: True if successful, False otherwise
        """
        if not self.dynamodb_table:
            return False
            
        timestamp = datetime.now(timezone.utc).isoformat()
        
        try:
            self.sync_table.put_item(
                Item={
                    "resource_type": resource_type,
                    "last_sync_timestamp": timestamp,
                    "updated_at": timestamp
                }
            )
            print(f"Recorded sync timestamp for {resource_type}: {timestamp}")
            return True
        except Exception as e:
            print(f"Error recording sync timestamp: {str(e)}")
            return False
        
    def get_last_sync_timestamp(self, resource_type):
        """Get the timestamp of the last API request for a resource type.
        
        Args:
            resource_type (str): Type of resource
            
        Returns:
            str: Timestamp in ISO format, or None if not found
        """
        if not self.dynamodb_table:
            return None
            
        try:
            response = self.sync_table.get_item(
                Key={"resource_type": resource_type}
            )
            
            if "Item" in response:
                timestamp = response["Item"].get("last_sync_timestamp")
                print(f"Last sync timestamp for {resource_type}: {timestamp}")
                try:
                    # Validate and format to a required ISO 8601 date
                    last_sync = datetime.fromisoformat(timestamp)
                    formatted = last_sync.strftime("%Y-%m-%dT%H:%M:%S.") + f"{last_sync.microsecond // 10000:02d}"
                    return formatted
                except (ValueError, TypeError):
                    print(f"Invalid timestamp format for {resource_type}: {timestamp}")
                    return None
            return None
        except Exception as e:
            print(f"Error retrieving sync timestamp: {str(e)}")
            return None
    
    def upload_to_s3(self, data, resource_type):
        """Upload data to S3.
        
        Args:
            data (list): List of entry resources
            resource_type (str): Type of resource
            
        Returns:
            bool: True if successful, False otherwise
        """
        if not data:
            print(f"No {resource_type} data to upload.")
            return False
            
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        filename = f"{resource_type.lower()}/{timestamp}_{resource_type.lower()}.json"
        
        # If dry run is enabled, don't actually upload to S3
        if self.dry_run:
            print(f"DRY RUN: Would have uploaded {len(data)} {resource_type} records to s3://{self.s3_bucket}/{self.s3_key_prefix}{filename}")
            return True
            
        try:
            self.s3_client.put_object(
                Bucket=self.s3_bucket,
                Key=f"{self.s3_key_prefix}{filename}",
                Body=json.dumps(data),
                ContentType="application/json"
            )
            print(f"Successfully uploaded {len(data)} {resource_type} records to s3://{self.s3_bucket}/{self.s3_key_prefix}{filename}")
            return True
        except Exception as e:
            print(f"Error uploading to S3: {str(e)}")
            return False
    
    def sync_resource(self, resource_type, max_pages=None, page=1, query_params=None):
        """Sync a resource type from Halaxy API to S3.

        Args:
            resource_type (str): Type of resource to sync
            max_pages (int, optional): Maximum number of pages to sync. Defaults to None (all pages).
            page (int, optional): Starting page number. Defaults to 1.
            query_params (dict, optional): Additional query parameters to include.
            
        Returns:
            int: Total number of records synced
        """
        print(f"Starting sync for resource type: {resource_type}")
        if self.dry_run:
            print(f"DRY RUN MODE: Data will be fetched but not uploaded to S3 or recorded in DynamoDB")

        # Check if _lastUpdated is in query params - we'll use this flag later
        is_incremental_sync = query_params is not None and '_lastUpdated' in query_params
            
        total_records = 0
        current_page = page

        while True:
            print(f"Fetching {resource_type} - page {current_page}")
            
            data = self.fetch_resources(resource_type, current_page, query_params)
            
            if not data:
                break
            
            # Check if this is a Bundle with no results (total: 0)
            if data.get("total") == 0:
                print(f"Bundle response for {resource_type} on page {current_page} has total: 0 - no results found, stopping sync")
                break
            
            # Check if this is a valid Bundle with entries
            if not data.get("entry"):
                print(f"No entries found in response for {resource_type} on page {current_page}")
                break
            
            # Determine max_pages from the 'last' link if not already set
            if max_pages is None:
                last_link = next((link["url"] for link in data.get("link", []) if link["relation"] == "last"), None)
                if last_link:
                    try:
                        max_pages = int(last_link.split("page=")[-1].split("&")[0])
                        print(f"Determined max_pages: {max_pages}")
                    except ValueError:
                        print("Unable to determine max_pages from the 'last' link.")
            
            entries = data.get("entry", [])
            total_records += len(entries)

            if entries:
                self.upload_to_s3(entries, resource_type)
                if not self.dry_run:
                    print(f"Uploaded {len(entries)} records from page {current_page} to S3.")
            
            next_link = next((link["url"] for link in data.get("link", []) if link["relation"] == "next"), None)
            if not next_link or (max_pages and current_page >= max_pages):
                break
            
            if max_pages:
                percentage = (current_page / max_pages) * 100
                print(f"Progress: {percentage:.2f}%")
            
            current_page += 1

        # Record timestamp at the end of a successful incremental sync operation
        if not self.dry_run and is_incremental_sync and total_records > 0:
            print(f"Recording sync timestamp for {resource_type} after successful incremental sync")
            self.record_sync_timestamp(resource_type)
        elif self.dry_run and is_incremental_sync and total_records > 0:
            print(f"DRY RUN: Would have recorded sync timestamp for {resource_type} after successful incremental sync")
        
        mode_str = "DRY RUN " if self.dry_run else ""
        print(f"{mode_str}Completed {resource_type} sync with {total_records} total records.")
        return total_records