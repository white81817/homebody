import asyncio
import base64

import httpx


async def submit_and_poll(client, base_url, api_key, model_id, payload, timeout_s=240.0, poll_interval_s=1.5):
    headers = {"Authorization": f"Key {api_key}"}
    base = base_url.rstrip("/")

    async def get(url):
        if not url.startswith(base + "/"):
            raise ValueError("Unexpected queue origin")
        return (await client.get(url, headers=headers)).raise_for_status().json()

    async with asyncio.timeout(timeout_s):
        task = (
            (await client.post(f"{base}/{model_id}", headers=headers, json=payload)).raise_for_status().json()
        )
        while True:
            status = (await get(task["status_url"]))["status"]
            if status == "COMPLETED":
                return await get(task["response_url"])
            if status not in ("IN_QUEUE", "IN_PROGRESS"):
                raise RuntimeError("Generation failed")
            await asyncio.sleep(poll_interval_s)


async def _download(client, url, limit):
    if httpx.URL(url).scheme != "https":
        raise ValueError("Invalid asset URL")
    async with client.stream("GET", url) as response:
        response.raise_for_status()
        buf = bytearray()
        async for chunk in response.aiter_bytes():
            if len(buf) + len(chunk) > limit:
                raise ValueError("Asset too large")
            buf.extend(chunk)
        return bytes(buf)


def _image(data):
    return "data:image/png;base64," + base64.b64encode(data).decode()


async def remove_background_fal(client, settings, png_bytes):
    s = settings
    result = await submit_and_poll(
        client,
        s.fal_queue_base_url,
        s.fal_key.get_secret_value(),
        s.fal_bg_model,
        {"image_url": _image(png_bytes)},
        s.photo3d_timeout_s,
    )
    return await _download(client, result["image"]["url"], s.max_asset_bytes)


async def generate_3d_fal(client, settings, png_bytes):
    s = settings
    model = s.fal_3d_model
    image = _image(png_bytes)
    payload = {"image_url": image}
    if "hunyuan3d-v3" in model:
        payload = {"input_image_url": image, "generate_type": "LowPoly"}
    elif model == "fal-ai/trellis":
        payload.update(mesh_simplify=0.95, texture_size=1024)
    r = await submit_and_poll(
        client, s.fal_queue_base_url, s.fal_key.get_secret_value(), model, payload, s.photo3d_timeout_s
    )
    for obj in [
        r.get("model_mesh"),
        r.get("model_glb"),
        (r.get("model_urls") or {}).get("glb"),
        r.get("pbr_model"),
        r.get("base_model"),
    ]:
        if isinstance(obj, dict) and obj.get("url"):
            return await _download(client, obj["url"], s.max_asset_bytes)
    raise ValueError("Missing model")
