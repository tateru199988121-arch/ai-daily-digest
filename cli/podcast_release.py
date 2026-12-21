"""將同日各語言音檔放在同一個 GitHub Release。"""

from pathlib import Path

import httpx


def upload_episode(path: Path, repo: str, client: httpx.Client) -> str:
    tag = f"podcast-{path.stem[:10]}"
    api = f"https://api.github.com/repos/{repo}/releases"
    response = client.get(f"{api}/tags/{tag}")
    if response.status_code == 404:
        response = client.post(api, json={"tag_name": tag, "make_latest": "false"})
    response.raise_for_status()
    release = response.json()
    # GitHub 不允許同名資產，與 gh release upload --clobber 相同。
    for asset in release["assets"]:
        if asset["name"] == path.name:
            client.delete(f"{api}/assets/{asset['id']}").raise_for_status()
            break
    response = client.post(
        f"https://uploads.github.com/repos/{repo}/releases/{release['id']}/assets",
        params={"name": path.name},
        content=path.read_bytes(),
        headers={"Content-Type": "audio/mpeg"},
    )
    response.raise_for_status()
    return f"https://github.com/{repo}/releases/download/{tag}/{path.name}"
