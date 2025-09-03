const https = require('https');
const fs = require('fs');
const { exec } = require('child_process');

function fetchPatchVersions() {
    return new Promise((resolve, reject) => {
        https.get('https://ddragon.leagueoflegends.com/api/versions.json', (res) => {
            let data = '';
            res.on('data', chunk => data += chunk);
            res.on('end', () => {
                try {
                    const versions = JSON.parse(data);
                    resolve({ versions });
                } catch (err) {
                    reject(err);
                }
            });
        }).on('error', reject);
    });
}

async function downloadAndExtractGivenPatch(version) {
    const url = `https://ddragon.leagueoflegends.com/cdn/dragontail-${version}.tgz`;
    const filePath = `./raw_data/dragontail-${version}.tgz`;
    const extractPath = `./raw_data/patches/${version}`;

    console.log(`Downloading patch ${version}...`);
    const file = fs.createWriteStream(filePath);
    await new Promise((resolve, reject) => {
        https.get(url, (response) => {
            response.pipe(file);
            file.on('finish', () => {
                file.close(resolve);
            });
        }).on('error', (err) => {
            fs.unlink(filePath, () => reject(err));
        });
    });

    console.log(`Extracting patch ${version}...`);
    await new Promise((resolve, reject) => {
        exec(`mkdir -p ${extractPath} && tar -xzf ${filePath} -C ${extractPath}`, (err) => {
            if (err) reject(err);
            else resolve();
        });
    });

    fs.unlinkSync(filePath); // Clean up the downloaded .tgz file
    console.log(`Patch ${version} downloaded and extracted successfully.`);
}

async function downloadAndExtractPatches() {
    try {
        const { versions } = await fetchPatchVersions();
        const promises = [];
        for (const version of versions) {
            promises.push(downloadAndExtractGivenPatch(version));
        }
        await Promise.all(promises);
    } catch (error) {
        console.error('Error downloading and extracting patches:', error);
    }
}

// Example usage:
downloadAndExtractPatches();

