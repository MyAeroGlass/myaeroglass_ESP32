# MyAeroGlass web version (single airport) v2.0.0

Fresh folder. Control is a web page served by the device. No BLE, no phone app.

## Files to copy to the ESP32 root (Thonny: File > Save as > MicroPython device)

    main.py
    config.py
    config.json        (set ssid/password through the web page, not here)
    led_handler.py
    metar_handler.py
    wifi_handler.py
    scheduler.py       (new)
    web_server.py      (new)
    index.html         (new)
    ota_handler.py

CLAUDE.md and README.md stay on your Mac.
Old files you can delete from the device: ble_handler.py, the aioble/ folder.
Keep boot.py as the one-line comment.

## Using it

1. Join the WiFi "MyAeroGlass Gift Edition" and open http://192.168.4.1
2. Scan, pick your network, enter the password, Join.
3. After it connects: http://myaeroglass.local (or the IP shown on the page).

## Not yet done

OTA firmware update. First on-device test of everything above.
