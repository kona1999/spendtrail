"""
Azure Setup Script — run this ONCE to initialize your Azure resources.

Steps performed:
  1. Validates Azure CLI is installed
  2. Creates a Resource Group
  3. Creates a Storage Account (free tier compatible)
  4. Creates the Blob container with Bronze/Silver/Gold structure
  5. Prints the connection string for your .env file
"""

import subprocess
import sys
import json

RESOURCE_GROUP = "finance-pipeline-rg"
STORAGE_ACCOUNT = "financepipelinesa"   # must be globally unique, lowercase, 3–24 chars
LOCATION = "eastus"
CONTAINER_NAME = "finance-pipeline"


def run(cmd: str, check: bool = True) -> str:
    print(f"  $ {cmd}")
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if check and result.returncode != 0:
        print(f"ERROR: {result.stderr}")
        sys.exit(1)
    return result.stdout.strip()


def check_az_cli():
    print("Checking Azure CLI...")
    result = subprocess.run("az --version", shell=True, capture_output=True)
    if result.returncode != 0:
        print("Azure CLI not found. Install it from: https://aka.ms/installazureclimacos")
        sys.exit(1)
    print("  Azure CLI found.")


def az_login():
    print("\nLogging in to Azure (browser will open)...")
    run("az login")


def create_resource_group():
    print(f"\nCreating resource group: {RESOURCE_GROUP} in {LOCATION}")
    run(f"az group create --name {RESOURCE_GROUP} --location {LOCATION}")


def create_storage_account():
    print(f"\nCreating storage account: {STORAGE_ACCOUNT}")
    run(
        f"az storage account create "
        f"--name {STORAGE_ACCOUNT} "
        f"--resource-group {RESOURCE_GROUP} "
        f"--location {LOCATION} "
        f"--sku Standard_LRS "        # Cheapest — free tier compatible
        f"--kind StorageV2 "
        f"--access-tier Hot"
    )


def enable_hierarchical_namespace():
    """Enable Data Lake Gen2 features for proper folder structure."""
    print("\nEnabling hierarchical namespace (Data Lake Gen2)...")
    run(
        f"az storage account update "
        f"--name {STORAGE_ACCOUNT} "
        f"--resource-group {RESOURCE_GROUP} "
        f"--enable-hierarchical-namespace true",
        check=False  # May not be available on free tier — non-fatal
    )


def create_container():
    print(f"\nCreating blob container: {CONTAINER_NAME}")
    conn_str = get_connection_string()
    run(
        f'az storage container create '
        f'--name {CONTAINER_NAME} '
        f'--connection-string "{conn_str}"'
    )


def create_folder_structure():
    """Create placeholder blobs to establish Bronze/Silver/Gold folders."""
    conn_str = get_connection_string()
    print("\nCreating Bronze / Silver / Gold folder structure...")
    for layer in ["bronze", "silver", "gold"]:
        placeholder = f"{layer}/.keep"
        run(
            f'az storage blob upload '
            f'--container-name {CONTAINER_NAME} '
            f'--name "{placeholder}" '
            f'--data "" '
            f'--connection-string "{conn_str}"',
            check=False
        )
    print("  Folders created: bronze/, silver/, gold/")


def get_connection_string() -> str:
    result = run(
        f"az storage account show-connection-string "
        f"--name {STORAGE_ACCOUNT} "
        f"--resource-group {RESOURCE_GROUP} "
        f"--output json"
    )
    data = json.loads(result)
    return data["connectionString"]


def print_env_instructions(conn_str: str):
    print("\n" + "=" * 60)
    print("SETUP COMPLETE!")
    print("=" * 60)
    print("\nAdd the following to your .env file:\n")
    print(f"AZURE_STORAGE_CONNECTION_STRING={conn_str}")
    print(f"AZURE_STORAGE_ACCOUNT_NAME={STORAGE_ACCOUNT}")
    print(f"AZURE_CONTAINER_NAME={CONTAINER_NAME}")
    print("\nThen run the dashboard with:")
    print("  streamlit run dashboard/app.py")
    print("=" * 60)


if __name__ == "__main__":
    check_az_cli()
    az_login()
    create_resource_group()
    create_storage_account()
    enable_hierarchical_namespace()
    create_container()
    create_folder_structure()
    conn_str = get_connection_string()
    print_env_instructions(conn_str)
