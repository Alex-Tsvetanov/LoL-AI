#!/bin/bash

# Function to fetch patch versions
fetch_patch_versions() {
    curl -s https://ddragon.leagueoflegends.com/api/versions.json
}

# Function to download and extract a given patch
download_and_extract_patch() {
    local version="$1"
    local url="https://ddragon.leagueoflegends.com/cdn/dragontail-${version}.tgz"
    local file_path="./raw_data/dragontail-${version}.tgz"
    local extract_path="./raw_data/patches/${version}"

    echo "Downloading patch ${version}..."
    curl -s -o "$file_path" "$url"

    echo "Extracting patch ${version}..."
    mkdir -p "$extract_path"
    tar -xzf "$file_path" -C "$extract_path"

    rm "$file_path" # Clean up the downloaded .tgz file
    echo "Patch ${version} downloaded and extracted successfully."
}

# Main function to download and extract all patches
download_and_extract_patches() {
    local versions_json
    versions_json=$(fetch_patch_versions)

    # Parse JSON and iterate over versions
    echo "$versions_json" | jq -r '.[]' | while read -r version; do
        download_and_extract_patch "$version"
    done
}

# Ensure jq is installed
if ! command -v jq &> /dev/null; then
    echo "jq is required but not installed. Please install jq and try again."
    exit 1
fi

# Run the main function
download_and_extract_patches
