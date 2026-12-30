def test_demo_assets_are_served_without_exposing_private_data(client):
    test_client, _ = client
    response = test_client.get("/")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert "SupportFlow" in response.text
    for path, content_type in [
        ("/demo-assets/app.js", "javascript"),
        ("/demo-assets/style.css", "text/css"),
    ]:
        asset = test_client.get(path)
        assert asset.status_code == 200
        assert content_type in asset.headers["content-type"]
    assert test_client.get("/api/v1/tickets").status_code == 401
