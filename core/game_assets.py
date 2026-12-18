"""OCR readers for top-bar in-game resources (AP, Pyroxene, Credit Points)."""

import time

AP_REGIONS = {
    True: {
        'CN': (485, 23, 586, 54),
        'Global': (536, 26, 619, 44),
        'JP': (536, 26, 619, 44),
    },
    False: {
        'CN': (530, 10, 642, 40),
        'Global': (502, 13, 612, 33),
        'JP': (502, 13, 612, 33),
    },
}

PYROXENE_REGIONS = {
    True: {
        'CN': (871, 25, 967, 52),
        'Global': (871, 25, 967, 52),
        'JP': (897, 26, 1008, 44),
    },
    False: {
        'CN': (965, 10, 1070, 40),
        'Global': (961, 10, 1072, 40),
        'JP': (932, 13, 1069, 33),
    },
}

CREDIT_POINTS_REGIONS = {
    True: {
        'CN': (671, 20, 832, 52),
        'Global': (671, 20, 819, 52),
        'JP': (700, 26, 847, 44),
    },
    False: {
        'CN': (745, 10, 912, 40),
        'Global': (741, 10, 912, 40),
        'JP': (714, 13, 859, 33),
    },
}


def get_ap(self, is_main_page=False):
    region = AP_REGIONS[bool(is_main_page)][self.server]
    previous_max = self.config_set.config.ap.get("max", -1)
    if previous_max > 240:
        # An earlier misread above the level 90 cap must not block valid readings.
        previous_max = -1
    readings = []
    previous_reading = None
    for attempt in range(2):
        ocr_res = self.ocr.get_region_res(
            self, region, "en-us", "AP", "0123456789/"
        )
        readings.append(ocr_res.strip().split('/'))
        try:
            count, maximum = (int(value) for value in ocr_res.split('/'))
            # AP can overflow its cap. A lower cap may mean an account
            # switch; accept it only after two matching, valid readings.
            if 0 <= count <= 999 and 24 <= maximum <= 240:
                if maximum >= previous_max or previous_reading == (count, maximum):
                    self.config_set.set("ap", {
                        "count": count, "max": maximum, "time": time.time()
                    })
                    return count
                previous_reading = (count, maximum)
        except ValueError:
            pass
        if attempt == 0:
            self.logger.warning(f"Suspicious AP reading: {ocr_res!r}; retrying once.")
            time.sleep(0.3)  # Let a returning page finish rendering before reading again.
            self.update_screenshot_array()
            # Leave extra room for the last digits on the retry crop.
            region = (region[0], region[1], region[2] + 16, region[3])

    # A truncated cap must not discard a consistent current AP reading. Reuse
    # only a previously validated cap, with both reads agreeing on the count
    # and both cap fragments matching its prefix; never infer the AP count.
    cap = str(previous_max)
    if (24 <= previous_max <= 240
            and all(len(parts) == 2 and parts[0].isdecimal()
                    and len(parts[1]) < len(cap) and cap.startswith(parts[1]) for parts in readings)
            and int(readings[0][0]) == int(readings[1][0]) <= 999):
        count = int(readings[1][0])
        self.logger.info(f"AP cap truncated; keeping previously recorded cap {previous_max}.")
        self.config_set.set("ap", {"count": count, "max": previous_max, "time": time.time()})
        return count

    self.logger.warning("Failed to get AP.")
    return 999


def _read_currency_asset(baas, regions, label: str, config_key: str, is_main_page=False) -> int:
    """Read a comma-formatted integer currency via OCR and persist it to config."""
    region = regions[bool(is_main_page)][baas.server]
    ocr_res = baas.ocr.get_region_res(baas, region, 'en-us', label, '0123456789,', 0.2)
    digits = ''.join(ch for ch in ocr_res if ch.isdigit())
    value = int(digits) if digits else 0
    baas.config_set.set(config_key, {'count': value, 'time': time.time()})
    return value


def get_pyroxene(baas, is_main_page=False) -> int:
    """Read current Pyroxene count via OCR and persist it to config."""
    return _read_currency_asset(baas, PYROXENE_REGIONS, 'Pyroxene', 'pyroxene', is_main_page)


def get_creditpoints(baas, is_main_page=False) -> int:
    """Read current Credit Points via OCR and persist it to config."""
    return _read_currency_asset(baas, CREDIT_POINTS_REGIONS, 'Credit Points', 'creditpoints', is_main_page)
