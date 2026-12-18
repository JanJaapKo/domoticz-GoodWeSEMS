# Copyright 2019 Dylian Melgert
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is furnished
# to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS
# FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
# COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN
# AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION
# WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.


# this module describes the information returned by the GoodWe SEMS portal
# the following terms are used:
# power station: this the site of power generation, typically a physical adress with one or more inverters
# inverter: a piece of equipment that converts the DC power of the panels (grouped in strings) to AC power
# string: a series of solar panels connected to 1 input of the inverter

import json
import requests
import time
import exceptions
import logging
import hashlib
import base64
import uuid
import math
from urllib.parse import quote, urlsplit

NEW_LOGIN_URL = "https://semsplus.goodwe.com/web/sems/sems-user/api/v1/auth/cross-login"
_RequestTimeout = 30
_SuccessCodes = {0, "0", "00000"}
_WebTelecountingPeriodCacheSeconds = 600
_BrowserUserAgent = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:116.0) "
    "Gecko/20100101 Firefox/116.0"
)

_NewLoginHeaders = {
    "Content-Type": "application/json",
    "Accept": "application/json, */*;q=0.5",
    "token": '{"uid":"","timestamp":0,"token":"","client":"semsPlusWeb","version":"","language":"en"}',
}

_NewLoginFallbackApi = "https://eu-gateway.semsportal.com/web/sems"

try:
    import DomoticzEx as Domoticz
    debug = False
except ImportError:
    import fakeDomoticz as Domoticz
    debug = True

class Inverter:
    """
    A class to describe the methods and properties of a GoodWe inverter
    """
    domoticzDevices = 35
    inverterTemperatureUnit = 1
    inverterStateUnit = 9
    outputCurrentUnit = 2
    outputVoltageUnit = 3
    outputPowerUnit = 4
    inputVoltage1Unit = 5
    inputAmps1Unit = 6
    inputPower1Unit = 14
    inputPower2Unit = 15
    inputPower3Unit = 16
    inputPower4Unit = 17
    inputVoltage2Unit = 7
    inputVoltage3Unit = 10
    inputVoltage4Unit = 12
    inputAmps2Unit = 8
    inputAmps3Unit = 11
    inputAmps4Unit = 13
    outputFreq1Unit = 18
    inverterStateCommand = 19
    outputVoltageBUnit = 20
    outputVoltageCUnit = 21
    outputCurrent3PhaseUnit = 24

    def __init__(self, inverterData):
        if not isinstance(inverterData, dict):
            raise TypeError("Inverter data must be a dictionary")

        self._sn = (
            inverterData.get("sn")
            or inverterData.get("serialNumber")
            or inverterData.get("id")
            or "unknown"
        )
        self._name = (
            inverterData.get("name")
            or inverterData.get("deviceName")
            or inverterData.get("title")
            or inverterData.get("model")
            or self._sn
        )

        if "name" not in inverterData and self._sn:
            logging.warning(
                "SEMS inverter payload missing 'name' for serial '%s'; using fallback name '%s'",
                self._sn,
                self._name,
            )

    def __repr__(self):
        return "Inverter type: '" + self._name + "' with serial number: '" + self._sn + "'"

    @property
    def serialNumber(self):
        return self._sn
    
    @property
    def type(self):
        return self._name

class PowerStation:
    """
    A class to describe the methods and properties of a GoodWe PowerStation.
    A power station is typically 1 adress with 1 or more inverters.
    """

    _name = ""
    _address = ""
    _id = ""
    inverters = None
    _firstDevice = 0
    
    def __init__(self, stationData=None, id=None, firstDevice=0):
        self.inverters = {}
        if stationData is None:
            self._id = id or ""
            self._name = ""
            self._address = ""
            self._firstDevice = firstDevice
            return

        self._firstDevice = firstDevice
        info = stationData.get("info", {}) if isinstance(stationData, dict) else {}
        self._id = (
            info.get("powerstation_id")
            or info.get("powerStationId")
            or info.get("id")
            or stationData.get("id")
            or id
            or ""
        )
        self._name = (
            info.get("stationname")
            or info.get("name")
            or info.get("powerstation_name")
            or self._id
            or "unknown station"
        )
        self._address = info.get("address") or info.get("station_address") or ""

        inverter_data = stationData.get("inverter", []) if isinstance(stationData, dict) else []
        if not isinstance(inverter_data, list):
            logging.warning(
                "SEMS station payload for station '%s' did not contain a valid inverter list; creating empty station model",
                self._id or "unknown",
            )
            inverter_data = []

        logging.debug("create station with id: '%s' and inverters: %s", self._id, len(inverter_data))
        self.createInverters(inverter_data)
            
    def __repr__(self):
        return "Station ID: '" + self._id + "', name: '" + self._name + "', inverters: " + str(len(self.inverters))
    
    def createInverters(self, inverterData):
        for inverter in inverterData:
            if not isinstance(inverter, dict):
                logging.warning("Ignoring non-dictionary inverter payload in power station '%s'", self._id or "unknown")
                continue

            serial = inverter.get("sn") or inverter.get("serialNumber") or inverter.get("id")
            if not serial:
                logging.warning(
                    "Ignoring inverter payload without serial number in power station '%s'",
                    self._id or "unknown",
                )
                continue

            self.inverters[serial] = Inverter(inverter)
            logging.debug("inverter created: '%s'", serial)
            self._firstDevice += self.inverters[serial].domoticzDevices
  
    @property
    def id(self):
        return self._id

    @property
    def name(self):
        return self._name
        
    @property
    def numInverters(self):
        return len(self.inverters)

    @property
    def firstFreeDeviceNum(self):
        return self._firstDevice
        
    @firstFreeDeviceNum.setter
    def firstFreeDeviceNum(self,val):
        self._firstDevice = val
        
    def maxDeviceNum(self):
        _maxDeviceNum = 0
        for inv in self.inverters.values():
            _maxDeviceNum += inv.domoticzDevices
        return _maxDeviceNum

class _GoodWeAccountBase:
    """
    A class to describe the methods and properties of a GoodWe account.
    An account consists of 1 or more power stations.
    """

    tokenAvailable = False
    Address = ""
    Port = ""
    token = ""
    INVERTER_STATE = {
        -1: 'offline',
        0: 'waiting',
        1: 'generating',
        2: 'error'
    }

    powerStationList = {}
    powerStationIndex = 0

    def __init__(self, Address, Port, User, Password):
        self.Address = Address
        self.Port = Port
        self.Username = User
        self.Password = Password
        self.base_url = ""
        self.token = {}
        self._webTelecountingPeriodCache = {}
        return

    @property
    def numStations(self):
        return len(self.powerStationList)
        
    def createStationV2(self, stationData, stationId=None):
        powerStation = PowerStation(stationData=stationData, id=stationId)
        stationId = powerStation.id or stationId
        self.powerStationList[stationId] = powerStation
        logging.debug("PowerStation created: '" + stationId + "'")

    def stationDataRequestV2(self, stationId):
        for i in range(1, 4):
            try:
                logging.debug("build SEMS+ station data request, attempt: " + str(i))
                responseData = self.stationDataRequest(stationId)
                if not responseData:
                    return
                if isinstance(responseData, dict) and isinstance(responseData.get("inverter"), list):
                    logging.debug("Received normalized SEMS+ telemetry data")
                    return responseData
                raise exceptions.FailureWithoutErrorCode
            except requests.exceptions.RequestException as exp:
                logging.error("RequestException: " + str(exp))
                Domoticz.Error("RequestException: " + str(exp))
            time.sleep(i ** 3)
        else:
            raise exceptions.TooManyRetries

class GoodWeSEMSPlus(_GoodWeAccountBase):
    """
    A class to handle the GoodWe SEMS+ API.
    """

    def _refreshWebSession(self):
        logging.info("SEMS+ session rejected; requesting a fresh login")
        self.tokenAvailable = False
        return self.tokenRequest() == 200 and self.tokenAvailable

    def powerStationListRequest(self):
        """Retrieve stations from the authenticated SEMS+ Web API."""
        url_part = "/sems-plant/api/portal/stations/page"
        for attempt in range(2):
            api_base = self.base_url.rstrip("/")
            headers = self.apiRequestHeadersV2()
            if isinstance(self.token, dict) and self.token.get("client") == "semsPlusWeb":
                signature = self._generate_signature(self.token)
                if signature:
                    headers["X-Signature"] = signature

            response = requests.post(
                api_base + url_part,
                headers=headers,
                json={"current": 1, "size": 100},
                timeout=10,
            )
            response.raise_for_status()
            try:
                api_response = response.json()
            except json.decoder.JSONDecodeError as exp:
                raise exceptions.GoodweException("Power station list response was not valid JSON") from exp

            if isinstance(api_response, dict) and str(api_response.get("code", "")).upper() == "C0602":
                logging.debug("SEMS+ stations/page returned C0602; response body: %s", response.text)
                if attempt == 0 and self._refreshWebSession():
                    continue

            if isinstance(api_response, dict) and "code" in api_response and api_response["code"] not in _SuccessCodes:
                raise exceptions.GoodweException(
                    "Power station list request failed: "
                    + str(api_response.get("msg", api_response["code"]))
                )
            return api_response.get("data", api_response) if isinstance(api_response, dict) else api_response

    def _openApiPost(self, path, payload):
        if not isinstance(self.token, dict) or not self.token.get("token"):
            raise exceptions.GoodweException("Request a SEMS+ token before querying OpenAPI endpoints")

        api_url = self.token.get("api") or self.base_url
        parsed_api_url = urlsplit(api_url)
        if not parsed_api_url.scheme or not parsed_api_url.netloc:
            raise exceptions.GoodweException("SEMS+ token response does not contain a valid API URL")
        api_base = f"{parsed_api_url.scheme}://{parsed_api_url.netloc}"
        token_header = json.dumps(self.token)

        response = requests.post(
            api_base + path,
            headers={
                "Authorization": "Bearer " + self.token["token"],
                "token": token_header,
                "Request-Id": str(uuid.uuid4()),
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json=payload,
            timeout=_RequestTimeout,
        )
        response.raise_for_status()
        api_response = response.json()
        if not isinstance(api_response, dict) or api_response.get("code") != "00000":
            message = api_response.get("msg", api_response) if isinstance(api_response, dict) else api_response
            raise exceptions.GoodweException("GoodWe OpenAPI request failed: " + str(message))
        return api_response

    def openApiDeviceListRequest(self, stationId):
        """Query the OpenAPI device list for a station UUID."""
        return self._openApiPost(
            "/goodwe/integration/api/v1/base-info/plant/devices",
            {"searchType": 1, "searchKey": [stationId]},
        )

    def openApiDeviceTelemetryRequest(self, serialNumbers, deviceType):
        """Query real-time telemetry for up to 100 devices of one type."""
        if isinstance(serialNumbers, str):
            serialNumbers = [serialNumbers]
        if not serialNumbers or len(serialNumbers) > 100:
            raise ValueError("serialNumbers must contain between 1 and 100 device serial numbers")

        return self._openApiPost(
            "/goodwe/integration/api/v1/realtime/devices",
            {"sns": list(serialNumbers), "deviceType": deviceType},
        )

    def _hash_password_for_new_login(self, password):
        md5_hex = hashlib.md5(password.encode("utf-8")).hexdigest()
        return base64.b64encode(md5_hex.encode("utf-8")).decode("utf-8")

    def _extract_login_token(self, apiResponse, fallback_api_url=None):
        if not isinstance(apiResponse, dict):
            logging.error("SEMS login response invalid: %s", apiResponse)
            Domoticz.Error("SEMS login response invalid")
            return None
        code = apiResponse.get("code")
        if code not in _SuccessCodes:
            err_msg = apiResponse.get("msg", apiResponse.get("description", "Unknown error"))
            logging.error(
                "SEMS login failed with code: %s, msg: %s, description: %s",
                code,
                apiResponse.get("msg"),
                apiResponse.get("description"),
            )
            Domoticz.Error(f"SEMS login failed with code: {code}, msg: {err_msg}")
            return None
        token_data = apiResponse.get("data")
        if not isinstance(token_data, dict) or not token_data:
            logging.error("SEMS login response missing or invalid token data: %s", apiResponse)
            Domoticz.Error("SEMS login response missing or invalid token data")
            return None

        api_url = apiResponse.get("api") if isinstance(apiResponse.get("api"), str) else token_data.get("api")
        if not api_url:
            api_url = fallback_api_url
        if not api_url:
            logging.error("SEMS login response missing api url: %s", apiResponse)
            Domoticz.Error("SEMS login response missing api url")
            return None

        token_dict = dict(token_data)
        token_dict["api"] = api_url
        if not token_dict.get("token"):
            logging.error("SEMS login response missing token field: %s", apiResponse)
            Domoticz.Error("SEMS login response missing token field")
            return None
        return token_dict

    def _get_new_login_token(self):
        login_data = {
            "account": self.Username,
            "pwd": self._hash_password_for_new_login(self.Password),
            "agreement": 1,
            "isChinese": False,
            "isLocal": True,
        }
        logging.debug("building SEMS+ login request")
        try:
            # Ensure a browser User-Agent is present while preserving endpoint headers
            headers = {"User-Agent": _BrowserUserAgent, **_NewLoginHeaders}
            r = requests.post(NEW_LOGIN_URL, headers=headers, json=login_data, timeout=_RequestTimeout)
        except requests.exceptions.RequestException as exp:
            logging.error("SEMS+ new login request failed: %s", exp)
            Domoticz.Error("SEMS+ new login request failed: " + str(exp))
            return None

        try:
            apiResponse = r.json()
        except json.decoder.JSONDecodeError as exp:
            logging.error("SEMS+ new login JSONDecodeError: %s", exp)
            Domoticz.Error("SEMS+ new login JSONDecodeError: " + str(exp))
            return None

        return self._extract_login_token(apiResponse, _NewLoginFallbackApi)

    def apiRequestHeadersV2(self):
        logging.debug("build SEMS+ apiRequestHeaders")
        return {
            "User-Agent": _BrowserUserAgent,
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'token': json.dumps(self.token)
        }

    def tokenRequest(self):
        logging.debug("build SEMS+ tokenRequest with username: '%s'", self.Username)
        token_data = self._get_new_login_token()
        if token_data is None:
            self.tokenAvailable = False
            return

        self.token = token_data
        self.tokenAvailable = True
        self.base_url = self.token.get("api")
        logging.debug("SEMS+ API token received for region: %s", self.token.get("region", "unknown"))
        return 200

    def stationDataRequest(self, stationId):
        return self.getWebData(stationId)

    def _generate_signature(self, token_data):
        # Generate X-Signature header used by SEMS+ Web endpoints
        try:
            epoch_ms = round(time.time() * 1000)
            digest = hashlib.sha256(f"{epoch_ms}@{token_data.get('uid','')}@{token_data.get('token','')}".encode()).hexdigest()
            sig = f"{digest}@{epoch_ms}"
            return base64.b64encode(sig.encode()).decode()
        except Exception as exp:
            logging.error("Failed to generate X-Signature: %s", exp)
            return None

    def _flatten_web_factors(self, response):
        if not isinstance(response, list):
            raise exceptions.GoodweException("SEMS+ factors response must be a list")
        factors = {}
        for group in response or []:
            if not isinstance(group, dict):
                continue
            if not isinstance(group.get("factors"), list):
                raise exceptions.GoodweException("SEMS+ response is missing a factors list")
            for factor in group["factors"]:
                if not isinstance(factor, dict) or factor.get("data") is None:
                    continue
                code = factor.get("code")
                if isinstance(code, str):
                    factors[code] = factor.get("data")
        if not factors:
            raise exceptions.GoodweException("SEMS+ response contains no measurements")
        return factors

    def _getWebResponse(self, url_part):
        api_base = self.base_url.rstrip("/")
        headers = self.apiRequestHeadersV2()
        if isinstance(self.token, dict) and self.token.get("client") == "semsPlusWeb":
            sig = self._generate_signature(self.token)
            if sig:
                headers["X-Signature"] = sig
        response = requests.get(api_base + url_part, headers=headers, timeout=10)
        response.raise_for_status()
        try:
            return response, response.json()
        except ValueError as exp:
            raise exceptions.GoodweException("SEMS+ response was not valid JSON") from exp

    def _webResponseData(self, response):
        if isinstance(response, dict):
            code = response.get("code")
            if "code" in response and (
                not isinstance(code, (str, int)) or isinstance(code, bool) or code not in _SuccessCodes
            ):
                raise exceptions.GoodweException(
                    "SEMS+ request failed: " + str(response.get("msg") or response.get("description") or response["code"])
                )
            return response.get("data")
        return response

    def _webNumber(self, value, field):
        if value is None:
            return None
        try:
            number = float(value)
            if isinstance(value, bool) or not math.isfinite(number):
                raise ValueError("not a finite measurement")
            return number
        except (TypeError, ValueError):
            logging.warning("Ignoring invalid SEMS+ measurement '%s': %r", field, value)
            return None

    def getWebInverterDevices(self, powerStationId):
        self._webDeviceListRequiresRelogin = False
        url_part = f"/sems-plant/api/stations/device/all-status?stationId={powerStationId}"
        r, json_response = self._getWebResponse(url_part)

        if isinstance(json_response, dict) and str(json_response.get("code", "")).upper() == "C0602":
            self._webDeviceListRequiresRelogin = True
            logging.debug("SEMS+ all-status returned C0602 (HTTP %s); response body: %s", r.status_code, r.text)
            return []

        result = self._webResponseData(json_response)
        if not isinstance(result, dict) or not isinstance(result.get("deviceDetailList"), list):
            raise exceptions.GoodweException("SEMS+ all-status response is missing a deviceDetailList")
        devices = []
        for device_group in (result.get("deviceDetailList", []) if isinstance(result, dict) else []):
            if not isinstance(device_group, dict):
                continue
            device_type = device_group.get("deviceType")
            # accept inverter and energy storage integrated cabinet
            if device_type not in ("INVERTER", "ENERGY_STORAGE_INTEGRATED_CABINET", "SMART_METER"):
                continue
            for status_group in device_group.get("statusDetailList", []):
                if not isinstance(status_group, dict):
                    continue
                detail_map = status_group.get("detailMap", {})
                if not isinstance(detail_map, dict):
                    continue
                for serial_number in status_group.get("snList", []):
                    if not isinstance(serial_number, str):
                        continue
                    detail = detail_map.get(serial_number, {})
                    if isinstance(detail, dict):
                        device = dict(detail)
                        device["deviceType"] = device_type
                        device["status"] = status_group.get("status")
                        devices.append(device)
        if not devices:
            self._webDeviceListRequiresRelogin = True
            logging.debug(
                "SEMS+ all-status returned no supported devices (HTTP %s); response body: %s",
                r.status_code,
                r.text,
            )
        return devices

    def getWebInverterTelemetry(self, powerStationId, serialNumber, device_type="INVERTER"):
        url_part = f"/sems-plant/api/equipments/{serialNumber}/telemetry?deviceType={device_type}&pwId={powerStationId}"
        _, json_response = self._getWebResponse(url_part)
        factors = self._flatten_web_factors(self._webResponseData(json_response))
        telemetry = {}
        # basic mappings used by plugin
        if isinstance(factors.get("sn"), str):
            telemetry["sn"] = factors.get("sn")
        if (v := self._webNumber(factors.get("Temperature"), "Temperature")) is not None:
            telemetry["tempperature"] = v
        # frequency
        fac = self._webNumber(factors.get("Fac", factors.get("fac")), "Fac")
        telemetry.setdefault("d", {})
        if fac is not None:
            telemetry["d"]["fac1"] = fac
        # AC values
        if (v := self._webNumber(factors.get("pAc"), "pAc")) is not None:
            power = self._webNumber(v * 1000, "output_power")
            if power is not None:
                telemetry["output_power"] = power
        def parse_numeric_values(raw):
            if raw is None:
                return []
            values = raw if isinstance(raw, (list, tuple)) else str(raw).replace("/", ",").split(",")
            parsed = []
            for item in values:
                number = self._webNumber(item, "AC voltage/current")
                if number is not None:
                    parsed.append(number)
            return parsed

        voltage_by_phase = {}
        for phase, keys in {
            "a": ("PHASE-A:Vac", "Vac1", "vac1"),
            "b": ("PHASE-B:Vac", "Vac2", "vac2"),
            "c": ("PHASE-C:Vac", "Vac3", "vac3"),
        }.items():
            values = [value for key in keys for value in parse_numeric_values(factors.get(key))]
            if values:
                voltage_by_phase[phase] = max(values)
                if phase in ("b", "c"):
                    telemetry[f"output_voltage_{phase}"] = max(values)

        primary_voltage = voltage_by_phase.get("a")
        if primary_voltage is None:
            generic_voltage = parse_numeric_values(factors.get("Vac", factors.get("vac")))
            primary_voltage = max(generic_voltage) if generic_voltage else next(
                (voltage_by_phase[phase] for phase in ("b", "c") if phase in voltage_by_phase),
                None,
            )
        if primary_voltage is not None:
            telemetry["output_voltage"] = primary_voltage

        current_by_phase = {}
        for phase, keys in {
            "a": ("PHASE-A:Iac", "Iac1", "iac1"),
            "b": ("PHASE-B:Iac", "Iac2", "iac2"),
            "c": ("PHASE-C:Iac", "Iac3", "iac3"),
        }.items():
            values = [value for key in keys for value in parse_numeric_values(factors.get(key))]
            if values:
                current_by_phase[phase] = max(values)
                if phase == "a":
                    telemetry["output_current_a"] = max(values)
                else:
                    telemetry[f"output_current_{phase}"] = max(values)

        generic_current = parse_numeric_values(factors.get("Iac", factors.get("iac")))
        primary_current = current_by_phase.get("a")
        if primary_current is None:
            primary_current = max(generic_current) if generic_current else None
        if primary_current is not None:
            telemetry["output_current"] = primary_current
        # MPPT inputs
        for idx in range(1, 5):
            vp = self._webNumber(factors.get(f"MPPT-{idx}:Vpv", factors.get(f"Vpv{idx}")), f"Vpv{idx}")
            ip = self._webNumber(factors.get(f"MPPT-{idx}:Ipv", factors.get(f"Ipv{idx}")), f"Ipv{idx}")
            if vp is not None and ip is not None:
                telemetry[f"pv_input_{idx}"] = "{:.1f}V/{:.1f}A".format(vp, ip)
        if not any(key not in ("sn", "d") for key in telemetry) and not telemetry["d"]:
            raise exceptions.GoodweException("SEMS+ telemetry contains no usable measurements")
        return telemetry

    def getWebBatteryDevices(self, powerStationId, serialNumber):
        url_part = (
            f"/sems-plant/api/equipments/{quote(serialNumber, safe='')}/relatedDevices"
            f"?sn={quote(serialNumber, safe='')}"
            "&deviceType=ENERGY_STORAGE_INTEGRATED_CABINET"
            f"&pwId={quote(powerStationId, safe='')}"
        )
        _, json_response = self._getWebResponse(url_part)
        devices = self._webResponseData(json_response)
        if isinstance(devices, dict):
            devices = devices.get("dataList")
        if not isinstance(devices, list):
            raise exceptions.GoodweException(
                "SEMS+ related-device response is missing a device list"
            )

        batteries = []
        seen_serial_numbers = set()
        for device in devices:
            if not isinstance(device, dict):
                continue
            device_type = device.get("type") or device.get("deviceType")
            battery_serial = device.get("sn")
            if (
                device_type != "BAT_SYS"
                or not isinstance(battery_serial, str)
                or not battery_serial.strip()
                or device.get("isConnected") is False
                or battery_serial in seen_serial_numbers
            ):
                continue
            seen_serial_numbers.add(battery_serial)
            batteries.append(device)
        return batteries

    def getWebBatteryTelemetry(self, powerStationId, serialNumber):
        url_part = (
            f"/sems-plant/api/equipments/{quote(serialNumber, safe='')}/telemetry"
            f"?deviceType=BAT_SYS&pwId={quote(powerStationId, safe='')}"
        )
        _, json_response = self._getWebResponse(url_part)
        factors = self._flatten_web_factors(self._webResponseData(json_response))
        telemetry = {}
        for source, target in (
            ("pBat", "power"),
            ("voltage", "voltage"),
            ("a", "current"),
            ("soc", "soc"),
            ("soh", "soh"),
            ("batSysTemp", "temperature"),
            ("aMaxChar", "max_charge_current"),
            ("aMaxDischar", "max_discharge_current"),
        ):
            if (value := self._webNumber(factors.get(source), source)) is not None:
                telemetry[target] = value * 1000 if source == "pBat" else value
        if not telemetry:
            raise exceptions.GoodweException(
                "SEMS+ battery telemetry contains no usable measurements"
            )
        return telemetry

    def getWebInverterTelecounting(self, powerStationId, serialNumber, device_type="INVERTER"):
        endpoint = f"/sems-plant/api/equipments/{serialNumber}/telecounting"
        common_query = f"deviceType={device_type}&pwId={powerStationId}"
        url_part = (
            f"{endpoint}?{common_query}"
            "&groups=telecounting_real&groups=telecounting_today"
        )
        _, json_response = self._getWebResponse(url_part)
        groups = self._webResponseData(json_response)
        self._flatten_web_factors(groups)

        cache_key = (powerStationId, serialNumber, device_type)
        cache = self._webTelecountingPeriodCache.get(cache_key)
        now = time.monotonic()
        if (
            cache is None
            or now - cache[0] >= _WebTelecountingPeriodCacheSeconds
        ):
            period_groups = []
            for period in ("week", "month", "year", "lifetime"):
                period_url = (
                    f"{endpoint}?{common_query}"
                    f"&groups=telecounting_real&groups=telecounting_{period}"
                )
                _, period_response = self._getWebResponse(period_url)
                response_groups = self._webResponseData(period_response)
                self._flatten_web_factors(response_groups)
                period_groups.extend(response_groups)
            self._webTelecountingPeriodCache[cache_key] = (
                time.monotonic(),
                period_groups,
            )
        else:
            period_groups = cache[1]

        factors = self._flatten_web_factors(groups + period_groups)
        counters = {}
        mapping = (
            ("proPvStatsToday", "eday"),
            ("proPvStatsTotal", "etotal"),
            ("proPvStatsWeek", "eweek"),
            ("proPvStatsMonth", "thismonthetotle"),
            ("proPvStatsYear", "eyear"),
            ("proCharStatsToday", "battery_charge_today"),
            ("proDischarStatsToday", "battery_discharge_today"),
            ("proCharStatsTotal", "battery_charge_total"),
            ("proDischarStatsTotal", "battery_discharge_total"),
        )
        for src, tgt in mapping:
            if (v := self._webNumber(factors.get(src), src)) is not None:
                counters[tgt] = v
        if "etotal" not in counters:
            raise exceptions.GoodweException("SEMS+ telecounting is missing a valid total energy counter")
        return counters

    def getWebData(self, powerStationId):
        # Build the legacy-shaped data object from SEMS+ Web responses
        inverters = []
        devices = self.getWebInverterDevices(powerStationId)
        if not devices and self._webDeviceListRequiresRelogin:
            logging.info("SEMS+ all-status returned no devices; refreshing the session and retrying once")
            if self._refreshWebSession():
                devices = self.getWebInverterDevices(powerStationId)
        if not devices:
            raise exceptions.GoodweException("SEMS+ all-status returned no supported devices after session recovery")
        for device in devices:
            sn = device.get("sn")
            if not isinstance(sn, str) or not sn.strip():
                logging.error("Skipping SEMS+ device without a serial number at station '%s'", powerStationId)
                continue
            device_type = device.get("deviceType", "INVERTER")
            non_producing = self.INVERTER_STATE.get(device.get("status")) in ("offline", "waiting")
            try:
                try:
                    telemetry = self.getWebInverterTelemetry(powerStationId, sn, device_type)
                except exceptions.GoodweException as exp:
                    if not non_producing or str(exp) != "SEMS+ telemetry contains no usable measurements":
                        raise
                    telemetry = {}
                try:
                    counters = self.getWebInverterTelecounting(powerStationId, sn, device_type)
                except exceptions.GoodweException as exp:
                    if not non_producing or str(exp) != "SEMS+ telecounting is missing a valid total energy counter":
                        raise
                    counters = {}
                if (not telemetry or counters.get("etotal") is None) and not non_producing:
                    raise exceptions.GoodweException("Incomplete SEMS+ telemetry or energy counters")
                if telemetry.get("sn", sn) != sn:
                    raise exceptions.GoodweException("SEMS+ telemetry serial number does not match the requested inverter")
            except (requests.exceptions.RequestException, exceptions.GoodweException) as exp:
                message = "Skipping update for inverter '%s' at station '%s': %s" % (sn, powerStationId, exp)
                logging.error(message)
                Domoticz.Error(message)
                continue
            inverter = {}
            inverter.update(device)
            inverter.update(telemetry)
            inverter.update(counters)
            if (
                inverter.get("subtype") == "store"
                or device_type == "ENERGY_STORAGE_INTEGRATED_CABINET"
            ):
                batteries = []
                try:
                    battery_devices = self.getWebBatteryDevices(powerStationId, sn)
                except (requests.exceptions.RequestException, exceptions.GoodweException) as exp:
                    message = (
                        "Failed to retrieve battery devices for inverter '%s' "
                        "at station '%s': %s" % (sn, powerStationId, exp)
                    )
                    logging.error(message)
                    Domoticz.Error(message)
                else:
                    for battery_device in battery_devices:
                        battery_sn = battery_device["sn"]
                        try:
                            battery_telemetry = self.getWebBatteryTelemetry(
                                powerStationId, battery_sn
                            )
                        except (
                            requests.exceptions.RequestException,
                            exceptions.GoodweException,
                        ) as exp:
                            message = (
                                "Failed to retrieve battery telemetry for battery "
                                "'%s' on inverter '%s': %s"
                                % (battery_sn, sn, exp)
                            )
                            logging.error(message)
                            Domoticz.Error(message)
                            continue
                        batteries.append({"sn": battery_sn, **battery_telemetry})
                if batteries:
                    inverter["batteries"] = batteries
            if non_producing and inverter.get("etotal") == 0:
                inverter.pop("etotal")
            # Normalize fields expected by legacy code
            # plugin expects keys like 'sn','status','fault_message','tempperature','d','output_current','output_voltage','output_power','etotal','pv_input_1'
            inverter.setdefault('fault_message', '')
            status = inverter.get('status')
            if not isinstance(status, (int, float)) or isinstance(status, bool) or status not in self.INVERTER_STATE:
                inverter.pop('status', None)
                if telemetry.get('output_power') is not None:
                    inverter['status'] = 1 if telemetry['output_power'] > 0 else 0
            if not isinstance(inverter.get('d'), dict):
                inverter['d'] = {}
            for field in ('battery', 'bms_status', 'battery_power'):
                inverter.setdefault(field, '')
            # map pv inputs
            if 'pv_input_1' in telemetry:
                inverter['pv_input_1'] = telemetry.get('pv_input_1')
            if 'pv_input_2' in telemetry:
                inverter['pv_input_2'] = telemetry.get('pv_input_2')
            if 'pv_input_3' in telemetry:
                inverter['pv_input_3'] = telemetry.get('pv_input_3')
            if 'pv_input_4' in telemetry:
                inverter['pv_input_4'] = telemetry.get('pv_input_4')
            # counters may have etotal in kWh; leave as-is
            inverters.append(inverter)
        if not inverters:
            raise exceptions.GoodweException(
                "No valid inverter readings for SEMS+ station '%s'; keeping previous Domoticz values" % powerStationId
            )
        return {
            'info': {
                'powerstation_id': powerStationId,
                'stationname': '',
                'address': '',
            },
            'inverter': inverters,
        }
