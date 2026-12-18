# Copyright 2021 Jan-Jaap Kostelijk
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
"""
<plugin key="GoodWeSEMS" name="GoodWe solar inverter via SEMS API" version="6.4.0" author="Jan-Jaap Kostelijk"> <!-- x-release-please-version -->
    <description>
        <h2>GoodWe inverter (via SEMS portal)</h2>
        <p>This plugin uses the GoodWe SEMS PLUS API to retrieve the status information of your GoodWe inverter.</p>
        <p>The retired legacy SEMS API is no longer supported.</p>
        <p>Version: 6.4.0</p> <!-- x-release-please-version -->
        <p>Important upgrade note: <a href="https://github.com/JanJaapKo/domoticz-GoodWeSEMS/wiki">plugin wiki</a></p>
        <h3>Configuration</h3>
        <ul>
            <li>Register your inverter at GoodWe SEMS portal (if not done already): <a href="https://www.semsportal.com">https://www.semsportal.com</a></li>
            <li>All power stations in your SEMS+ account are added to Domoticz automatically.</li>
            <li>Optionally provide a power station ID to limit the plugin to that station.</li>
        </ul>
    </description>
    <params>
        <param field="Address" label="SEMS Server" width="100px" required="true">
            <options>
                <option label="Europe" value="eu.semsportal.com"/>
                <option label="Australia" value="au.semsportal.com"/>
                <option label="Global" value="www.semsportal.com" default="true"/>
            </options>
        </param>
        <param field="Port" label="SEMS API Port" width="30px" required="true" default="443"/>
        <param field="Username" label="E-Mail address" width="300px" required="true"/>
        <param field="Password" label="Password" width="100px" required="true" password="true"/>
        <param field="Mode1" label="Power station ID (optional)" width="300px">
            <description>Optionally provide a power station ID to create and update devices only for that station. Leave empty to use all power stations returned by SEMS+.</description>
        </param>
        <param field="Mode2" label="Refresh interval" width="75px">
            <options>
                <option label="10s" value="1"/>
                <option label="30s" value="3"/>
                <option label="1m" value="6"/>
                <option label="5m" value="30" default="true"/>
                <option label="10m" value="60"/>
                <option label="15m" value="90"/>
                <option label="30m" value="180"/>
            </options>
        </param>
        <param field="Mode3" label="Peak power [W]" width="300px">
            <description>Optional: Peak power, supply values (separated by ';'): total power; power per string</description>
        </param>
        <param field="Mode6" label="Log level" width="75px">
            <options>
                <option label="Verbose" value="Verbose"/>
                <option label="Debug" value="Debug"/>
                <option label="Normal" value="Normal" default="true"/>
            </options>
        </param>
    </params>
</plugin>
"""
import json
#import Domoticz
try:
	import DomoticzEx as Domoticz
	debug = False
except ImportError:
    from fakeDomoticz import *
    from fakeDomoticz import Domoticz
    Domoticz = Domoticz()
    debug = True
import os
import sys, time
from datetime import datetime, timedelta
from GoodWe import GoodWeSEMSPlus
import exceptions
import logging
import requests

class GoodWeSEMSPlugin:
    runAgain = 6
    devicesUpdated = False
    goodWeAccount = None
    logger = None    
    
    baseDeviceIndex = 0
    maxDeviceIndex = 0

    def __init__(self):
        startNum = 0
        self.inverterTemperatureUnit = 1 + startNum
        self.inverterStateUnit = 9 + startNum
        self.outputCurrentUnit = 2 + startNum
        self.outputVoltageUnit = 3 + startNum
        self.outputPowerUnit = 4 + startNum
        self.inputVoltage1Unit = 5 + startNum
        self.inputAmps1Unit = 6 + startNum
        self.inputPower1Unit = 14 + startNum
        self.inputPower2Unit = 15 + startNum
        self.inputPower3Unit = 16 + startNum
        self.inputPower4Unit = 17 + startNum
        self.inputVoltage2Unit = 7 + startNum
        self.inputVoltage3Unit = 10 + startNum
        self.inputVoltage4Unit = 12 + startNum
        self.inputAmps2Unit = 8 + startNum
        self.inputAmps3Unit = 11 + startNum
        self.inputAmps4Unit = 13 + startNum
        self.outputFreq1Unit = 18 + startNum
        self.inverterStateCommand = 19 + startNum
        self.outputVoltageBUnit = 20 + startNum
        self.outputVoltageCUnit = 21 + startNum
        self.outputCurrent3PhaseUnit = 24 + startNum
        self.batteryChargeTodayUnit = 25 + startNum
        self.batteryDischargeTodayUnit = 26 + startNum
        self.batteryUnitStart = 27 + startNum
        self.batteryUnitsPerBattery = 8
        self.enabled = False
        return

    def establishToken(self):
        logging.debug("establishToken, token availability: '" + str(self.goodWeAccount.tokenAvailable)+ "'")
        if not self.goodWeAccount.tokenAvailable:
            self.goodWeAccount.powerStationList = {}
            self.goodWeAccount.powerStationIndex = 0
            self.devicesUpdated = False
            try:
                self.goodWeAccount.tokenAvailable = False
                self.goodWeAccount.tokenRequest()
                return self.goodWeAccount.tokenAvailable
            except (exceptions.GoodweException, exceptions.FailureWithMessage, exceptions.FailureWithoutMessage) as exp:
                logging.error("Failed to request data: " + str(exp))
                Domoticz.Error("Failed to request data: " + str(exp))
                return False
        else:
            return True

    def getDeviceData(self, stationId):
        if self.goodWeAccount.tokenAvailable:
            try:
                DeviceData = self.goodWeAccount.stationDataRequestV2(stationId)
            except exceptions.GoodweException as exp:
                logging.error("Failed to request data: " + str(exp))
                Domoticz.Error("Failed to request data: " + str(exp))
                return None
            return DeviceData

    def getPowerStationIds(self):
        try:
            response = self.goodWeAccount.powerStationListRequest()
            stations = response.get("data", response) if isinstance(response, dict) else response
            if isinstance(stations, dict):
                if any(
                    key in stations
                    for key in ("PowerStationId", "powerStationId", "id")
                ):
                    stations = [stations]
                else:
                    stations = stations.get(
                        "dataList",
                        stations.get(
                            "powerStationList",
                            stations.get(
                                "PowerStationList",
                                stations.get("list", stations.get("stations")),
                            ),
                        ),
                    )
            if not isinstance(stations, list):
                raise ValueError("Power station list response did not contain a station list")

            stationIds = []
            for station in stations:
                if not isinstance(station, dict):
                    continue
                stationId = station.get(
                    "PowerStationId",
                    station.get("powerStationId", station.get("id")),
                )
                if isinstance(stationId, str) and stationId.strip():
                    stationId = stationId.strip()
                    if stationId not in stationIds:
                        stationIds.append(stationId)

            if not stationIds:
                raise ValueError("No power station ID was returned by SEMS")

            configuredStationId = Parameters.get("Mode1", "")
            if isinstance(configuredStationId, str) and configuredStationId.strip():
                configuredStationId = configuredStationId.strip()
                if configuredStationId not in stationIds:
                    raise ValueError(
                        "Configured power station ID was not returned by SEMS+: "
                        + configuredStationId
                    )
                return [configuredStationId]
            return stationIds
        except (
            exceptions.GoodweException,
            requests.exceptions.RequestException,
            ValueError,
            TypeError,
        ) as exp:
            logging.error("Failed to retrieve Power Station IDs: %s", exp)
            Domoticz.Error("Failed to retrieve Power Station IDs: " + str(exp))
            return None

    def startDeviceUpdateV2(self):
        if self.establishToken() == False:
            logging.error("token not established")
            Domoticz.Error("token not established")
            return
        stationIds = self.getPowerStationIds()
        if not stationIds:
            return
        self.goodWeAccount.powerStationList = {}
        for stationId in stationIds:
            DeviceData = self.getDeviceData(stationId)
            if DeviceData is None:
                logging.error("DeviceData == None for power station '%s'", stationId)
                Domoticz.Error("DeviceData == None for power station '" + stationId + "'")
                continue
            self.goodWeAccount.createStationV2(DeviceData, stationId)
            self.updateDevices(DeviceData, stationId)

    def updateDevices(self, apiData, stationId):
        theStation = self.goodWeAccount.powerStationList[stationId]
        for inverter in apiData["inverter"]:
            logging.debug("inverter found with SN: '" + inverter["sn"] + "'")
            if inverter["sn"] in theStation.inverters:
                #theStation.inverters[inverter["sn"]].createDevices(Devices)
                self.createDevices(inverter["sn"], inverter)
                
                theInverter = theStation.inverters[inverter["sn"]]

                try:
                    currentEnergyCounter = float(
                        Devices[inverter["sn"]].Units[theInverter.outputPowerUnit].sValue.split(";")[1]
                    )
                except (KeyError, IndexError, ValueError, AttributeError):
                    currentEnergyCounter = 0
                if len(inverter['fault_message']) > 0:
                    Domoticz.Log("Fault message from GoodWe inverter (SN: " + inverter["sn"] + "): '" + str(inverter['fault_message']) + "'")
                    logging.info("Fault message from GoodWe inverter (SN: " + inverter["sn"] + "): '" + str(inverter['fault_message']) + "'")
                status = inverter.get("status")
                if status in self.goodWeAccount.INVERTER_STATE:
                    Domoticz.Log("Status of GoodWe inverter (SN: " + inverter["sn"] + "): '" + str(status) + ' ' + self.goodWeAccount.INVERTER_STATE[status] + "'")
                    logging.info("Status of GoodWe inverter (SN: " + inverter["sn"] + "): '" + str(status) + ' ' + self.goodWeAccount.INVERTER_STATE[status] + "'")
                    UpdateDevice(inverter["sn"], theInverter.inverterStateUnit, status+1, str((status+2)*10))
                if inverter.get("tempperature") is not None:
                    UpdateDevice(inverter["sn"],theInverter.inverterTemperatureUnit, 0, str(inverter["tempperature"]))
                if self.goodWeAccount.INVERTER_STATE.get(status) == 'generating' and inverter.get("d", {}).get("fac1") is not None:
                    UpdateDevice(inverter["sn"],theInverter.outputFreq1Unit, 0, str(inverter["d"]["fac1"]))
                for field, unit in (
                    ("output_current", theInverter.outputCurrentUnit),
                    ("output_voltage", theInverter.outputVoltageUnit),
                    ("output_voltage_b", theInverter.outputVoltageBUnit),
                    ("output_voltage_c", theInverter.outputVoltageCUnit),
                ):
                    if inverter.get(field) is not None:
                        UpdateDevice(inverter["sn"], unit, 0, str(inverter[field]), AlwaysUpdate=True)
                if (
                    inverter.get("output_current_b") is not None
                    or inverter.get("output_current_c") is not None
                ):
                    phase_currents = [inverter.get("output_current_" + phase) for phase in ("a", "b", "c")]
                    if all(current is not None for current in phase_currents):
                        UpdateDevice(
                            inverter["sn"],
                            theInverter.outputCurrent3PhaseUnit,
                            0,
                            ";".join(str(current) for current in phase_currents) + ";",
                            AlwaysUpdate=True,
                        )
                if inverter.get("output_power") is not None:
                    etotal = inverter.get("etotal")
                    if etotal is None or (etotal <= 0 and currentEnergyCounter > 0):
                        energyCounter = currentEnergyCounter
                    else:
                        energyCounter = etotal * 1000
                    outputPowerValue = str(inverter["output_power"]) + ";" + str(energyCounter)
                    UpdateDevice(inverter["sn"], theInverter.outputPowerUnit, 0, outputPowerValue, AlwaysUpdate=True)
                for idx in range(1, 5):
                    pv_input = inverter.get("pv_input_" + str(idx))
                    if pv_input is None:
                        continue
                    inputVoltage,inputAmps = pv_input.split('/')
                    inputPower = float(inputVoltage[:-1]) * float(inputAmps[:-1])
                    voltageUnit = getattr(theInverter, "inputVoltage" + str(idx) + "Unit")
                    ampsUnit = getattr(theInverter, "inputAmps" + str(idx) + "Unit")
                    powerUnit = getattr(theInverter, "inputPower" + str(idx) + "Unit")
                    UpdateDevice(inverter["sn"], voltageUnit, 0, inputVoltage, AlwaysUpdate=True)
                    UpdateDevice(inverter["sn"], ampsUnit, 0, inputAmps, AlwaysUpdate=True)
                    newCounter = calculateNewEnergy(inverter["sn"], powerUnit, inputPower)
                    UpdateDevice(inverter["sn"], powerUnit, 0, "{:5.1f};{:10.2f}".format(inputPower, newCounter), AlwaysUpdate=True)
                is_battery_inverter = (
                    inverter.get("subtype") == "store"
                    or inverter.get("deviceType") == "ENERGY_STORAGE_INTEGRATED_CABINET"
                )
                if is_battery_inverter:
                    for field, unit in (
                        ("battery_charge_today", self.batteryChargeTodayUnit),
                        ("battery_discharge_today", self.batteryDischargeTodayUnit),
                    ):
                        if inverter.get(field) is not None:
                            UpdateDevice(
                                inverter["sn"],
                                unit,
                                0,
                                str(inverter[field]),
                                AlwaysUpdate=True,
                            )
                    for battery_index, battery in enumerate(inverter.get("batteries", [])):
                        if not isinstance(battery, dict):
                            continue
                        unit_start = (
                            self.batteryUnitStart
                            + battery_index * self.batteryUnitsPerBattery
                        )
                        for field, offset in (
                            ("soc", 0),
                            ("power", 1),
                            ("voltage", 2),
                            ("current", 3),
                            ("soh", 4),
                            ("temperature", 5),
                            ("max_charge_current", 6),
                            ("max_discharge_current", 7),
                        ):
                            value = battery.get(field)
                            if value is not None:
                                if field == "power":
                                    power = round(float(value), 1)
                                    consumption = abs(power) if power < 0 else 0
                                    production = abs(power) if power > 0 else 0
                                    power_unit = unit_start + offset
                                    charge_total = inverter.get(
                                        "battery_charge_total",
                                        inverter.get("battery_charge_today", 0),
                                    )
                                    discharge_total = inverter.get(
                                        "battery_discharge_total",
                                        inverter.get("battery_discharge_today", 0),
                                    )
                                    charge_total = (
                                        charge_total
                                        if charge_total is not None
                                        else 0
                                    )
                                    discharge_total = (
                                        discharge_total
                                        if discharge_total is not None
                                        else 0
                                    )
                                    energy_counters = [
                                        str(charge_total * 1000),
                                        "0",
                                        str(discharge_total * 1000),
                                        "0",
                                    ]
                                    value = ";".join(
                                        energy_counters
                                        + [str(consumption), str(production)]
                                    )
                                UpdateDevice(
                                    inverter["sn"],
                                    unit_start + offset,
                                    0,
                                    str(value),
                                    AlwaysUpdate=True,
                                )
                #log data of battery
                Domoticz.Debug("Battery values: battery: '{0}', bms_status: '{1}', battery_power: '{2}'".format(inverter.get("battery", ""),inverter.get("bms_status", ""),inverter.get("battery_power", "")))
                logging.debug("Battery values: battery: '{0}', bms_status: '{1}', battery_power: '{2}'".format(inverter.get("battery", ""),inverter.get("bms_status", ""),inverter.get("battery_power", "")))

    def createDevices(self, serialNumber, inverterData=None):
        #create domoticz devices
        logging.debug("creating units for device with serial number: "+ serialNumber)
        thisDevice = Domoticz.Device(DeviceID=serialNumber) #use serial number as identifier for Domoticz.Device instance
        #numDevs = len(Devices[serialNumber].Units)
        if serialNumber not in Devices or self.inverterTemperatureUnit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter temperature (SN: " + serialNumber + ")", DeviceID=serialNumber,
                            Unit=(self.inverterTemperatureUnit), Type=80, Subtype=5).Create()
        #if self.outputCurrentUnit not in Devices:
        if serialNumber not in Devices or self.outputCurrentUnit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter output current (SN: " + serialNumber + ")", DeviceID=serialNumber,
                            Unit=(self.outputCurrentUnit), Type=243, Subtype=23).Create()
        if serialNumber not in Devices or self.outputVoltageUnit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter output voltage (SN: " + serialNumber + ")", DeviceID=serialNumber,
                            Unit=(self.outputVoltageUnit), Type=243, Subtype=8).Create()
        for field, unit, phase in (
            ("output_voltage_b", self.outputVoltageBUnit, "B"),
            ("output_voltage_c", self.outputVoltageCUnit, "C"),
        ):
            if (
                inverterData is not None
                and inverterData.get(field) is not None
                and (serialNumber not in Devices or unit not in Devices[serialNumber].Units)
            ):
                Domoticz.Unit(
                    Name="Inverter output voltage phase " + phase + " (SN: " + serialNumber + ")",
                    DeviceID=serialNumber,
                    Unit=unit,
                    Type=243,
                    Subtype=8,
                    Used=1,
                ).Create()
        if (
            inverterData is not None
            and (
                inverterData.get("output_current_b") is not None
                or inverterData.get("output_current_c") is not None
            )
            and (serialNumber not in Devices or self.outputCurrent3PhaseUnit not in Devices[serialNumber].Units)
        ):
            Domoticz.Unit(
                Name="Inverter output current (3-phase, SN: " + serialNumber + ")",
                DeviceID=serialNumber,
                Unit=self.outputCurrent3PhaseUnit,
                Type=89,
                Subtype=1,
                Used=1,
            ).Create()
        if serialNumber not in Devices or self.outputPowerUnit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter output power (SN: " + serialNumber + ")", DeviceID=serialNumber,
                            Unit=(self.outputPowerUnit), Type=243, Subtype=29,
                            Switchtype=4, Used=1).Create()
                            
        if serialNumber not in Devices or self.inverterStateUnit not in Devices[serialNumber].Units:
            Options = {"LevelActions": "|||",
                  "LevelNames": "|Offline|Waiting|Generating|Error",
                  "LevelOffHidden": "true",
                  "SelectorStyle": "1"}
            Domoticz.Unit(Name="Inverter state (SN: " + serialNumber + ")",
                            Unit=(self.inverterStateUnit), TypeName="Selector Switch", Image=1,
                            Options=Options, Used=1, DeviceID=serialNumber).Create()
                            
        if serialNumber not in Devices or self.inputVoltage1Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 1 voltage (SN: " + serialNumber + ")",
                            Unit=(self.inputVoltage1Unit), Type=243, Subtype=8, 
                            DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.inputAmps1Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 1 Current (SN: " + serialNumber + ")",
                            Unit=(self.inputAmps1Unit), Type=243, Subtype=23,
                            Switchtype=4, Used=0, DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.inputPower1Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 1 power (SN: " + serialNumber + ")",
                            Unit=(self.inputPower1Unit), Type=243, Subtype=29,
                            Switchtype=4, Used=1, DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.inputVoltage2Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 2 voltage (SN: " + serialNumber + ")",
                            Unit=(self.inputVoltage2Unit), Type=243, Subtype=8, Used=0, 
                            DeviceID=serialNumber).Create()
        #input string 2.. 4 are optional. Set devices to not-used
        if serialNumber not in Devices or self.inputAmps2Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 2 Current (SN: " + serialNumber + ")",
                            Unit=(self.inputAmps2Unit), Type=243, Subtype=23,
                            Switchtype=4, Used=0, DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.inputVoltage3Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 3 voltage (SN: " + serialNumber + ")",
                            Unit=(self.inputVoltage3Unit), Type=243, Subtype=8, Used=0, 
                            DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.inputAmps3Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 3 Current (SN: " + serialNumber + ")",
                            Unit=(self.inputAmps3Unit), Type=243, Subtype=23,
                            Switchtype=4, Used=0, DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.inputVoltage4Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 4 voltage (SN: " + serialNumber + ")",
                            Unit=(self.inputVoltage4Unit), Type=243, Subtype=8, Used=0, 
                            DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.inputAmps4Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 4 Current (SN: " + serialNumber + ")",
                            Unit=(self.inputAmps4Unit), Type=243, Subtype=23,
                            Switchtype=4, Used=0, DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.inputPower2Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 2 power (SN: " + serialNumber + ")",
                            Unit=(self.inputPower2Unit), Type=243, Subtype=29,
                            Switchtype=4, Used=0, DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.inputPower3Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 3 power (SN: " + serialNumber + ")",
                            Unit=(self.inputPower3Unit), Type=243, Subtype=29,
                            Switchtype=4, Used=0, DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.inputPower4Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter input 4 power (SN: " + serialNumber + ")",
                            Unit=(self.inputPower4Unit), Type=243, Subtype=29,
                            Switchtype=4, Used=0, DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.outputFreq1Unit not in Devices[serialNumber].Units:
            Domoticz.Unit(Name="Inverter output frequency 1 (SN: " + serialNumber + ")",
                            Unit=(self.outputFreq1Unit), TypeName="Custom",
                            Used=0, DeviceID=serialNumber).Create()
        if serialNumber not in Devices or self.inverterStateCommand not in Devices[serialNumber].Units:

            Options = {"LevelActions": "|||",
                  "LevelNames": "|Reboot|Waiting/off|N/A|Restart",
                  "LevelOffHidden": "true",
                  "SelectorStyle": "1"}
            Domoticz.Unit(Name="Inverter state control (SN: " + serialNumber + ")",
                            Unit=(self.inverterStateCommand), TypeName="Selector Switch", Image=1,
                            Options=Options, Used=0, DeviceID=serialNumber).Create()

        is_battery_inverter = (
            inverterData is not None
            and (
                inverterData.get("subtype") == "store"
                or inverterData.get("deviceType") == "ENERGY_STORAGE_INTEGRATED_CABINET"
            )
        )
        if is_battery_inverter:
            for field, unit, name in (
                (
                    "battery_charge_today",
                    self.batteryChargeTodayUnit,
                    "Battery charge today",
                ),
                (
                    "battery_discharge_today",
                    self.batteryDischargeTodayUnit,
                    "Battery discharge today",
                ),
            ):
                if (
                    inverterData.get(field) is not None
                    and (
                        serialNumber not in Devices
                        or unit not in Devices[serialNumber].Units
                    )
                ):
                    Domoticz.Unit(
                        Name=name + " (SN: " + serialNumber + ")",
                        DeviceID=serialNumber,
                        Unit=unit,
                        TypeName="Custom",
                        Options={"Custom": "kWh"},
                        Used=1,
                    ).Create()

            battery_sensors = (
                ("soc", 0, "Battery percentage", "General", None, 6),
                ("power", 1, "Battery in/output power", None, 250, 1),
                ("voltage", 2, "Battery voltage", None, 243, 8),
                ("current", 3, "Battery current", None, 243, 23),
                ("soh", 4, "Battery state of health", "General", None, 6),
                ("temperature", 5, "Battery temperature", None, 80, 5),
                ("max_charge_current", 6, "Battery max charge current", None, 243, 23),
                ("max_discharge_current", 7, "Battery max discharge current", None, 243, 23),
            )
            for battery_index, battery in enumerate(inverterData.get("batteries", [])):
                if not isinstance(battery, dict):
                    continue
                unit_start = (
                    self.batteryUnitStart
                    + battery_index * self.batteryUnitsPerBattery
                )
                for field, offset, name, type_name, device_type, subtype in battery_sensors:
                    unit = unit_start + offset
                    if (
                        battery.get(field) is None
                        or (
                            serialNumber in Devices
                            and unit in Devices[serialNumber].Units
                        )
                    ):
                        continue
                    unit_kwargs = {"TypeName": type_name} if type_name else {"Type": device_type}
                    Domoticz.Unit(
                        Name=(
                            name.replace(
                                "Battery ", "Battery " + str(battery_index + 1) + " ", 1
                            )
                            + " (SN: "
                            + serialNumber
                            + ")"
                        ),
                        DeviceID=serialNumber,
                        Unit=unit,
                        Subtype=subtype,
                        Used=1,
                        **unit_kwargs,
                    ).Create()

        if serialNumber in Devices:
            Domoticz.Debug("Number of Units: " + str(len(Devices[serialNumber].Units)) + ", number of units: " + str(len(Devices[serialNumber].Units)) + ")")
        else:
            Domoticz.Debug("no Device with Serial Number found")
        #Domoticz.Log("Number of Devices: " + str(len(Devices[serialNumber].Units)) + ", created for GoodWe inverter (SN: " + serialNumber + ")")
        

    def onStart(self):
        self.logger = logging.getLogger('root')
        self.log_filename = "goodwe "+Parameters["Name"]+".log"
        log_format = '%(asctime)s - %(levelname)-8s - %(filename)-18s - %(message)s'
        root_logger = logging.getLogger()
        if Parameters["Mode6"] in ("Verbose", "Debug"):
            root_logger.setLevel(logging.DEBUG)
        else:
            root_logger.setLevel(logging.INFO)

        # Ensure a file handler is always created for this plugin log file.
        for handler in list(root_logger.handlers):
            if isinstance(handler, logging.FileHandler) and os.path.abspath(getattr(handler, 'baseFilename', '')) == os.path.abspath(self.log_filename):
                root_logger.removeHandler(handler)
        file_handler = logging.FileHandler(self.log_filename)
        file_handler.setFormatter(logging.Formatter(log_format))
        file_handler.setLevel(root_logger.level)
        root_logger.addHandler(file_handler)

        if Parameters["Mode6"] == "Verbose":
            Domoticz.Debugging(1)
            #Domoticz.Status("Starting Goodwe SEMS API plugin, logging to file {0}".format(self.log_filename))
            DumpConfigToLog()
        elif Parameters["Mode6"] == "Debug":
            Domoticz.Debugging(2)
            #Domoticz.Status("Starting Goodwe SEMS API plugin, logging to file {0}".format(self.log_filename))
            DumpConfigToLog()
        Domoticz.Status("Starting Goodwe SEMS API plugin, logging to file {0}".format(self.log_filename))

        logging.info("starting plugin version "+Parameters["Version"])

        #check upgrading of version needs actions
        self.version = Parameters["Version"]
        self.enabled = self.checkVersion(self.version)
        if not self.enabled:
            return False

        self.goodWeAccount = GoodWeSEMSPlus(
            Parameters["Address"],
            Parameters["Port"],
            Parameters["Username"],
            Parameters["Password"],
        )
        self.runAgain = int(Parameters["Mode2"])

        self.startDeviceUpdateV2()

    def onStop(self):
        Domoticz.Log("onStop - Plugin is stopping.")
        logging.info("onStop - Plugin is stopping.")

    def onCommand(self, DeviceID, Unit, Command, Level, Hue):
        logging.debug("onCommand called for Device '" + str(DeviceID) + "', Unit '" + str(Unit) + "': Parameter '" + str(Command) + "', Level: " + str(Level))

    def onHeartbeat(self):
        if self.enabled:
            self.runAgain -= 1
            if self.runAgain <= 0:
                logging.debug("onHeartbeat called, starting SEMS+ device update.")
                self.startDeviceUpdateV2()
                self.runAgain = int(Parameters["Mode2"])

    def checkVersion(self, version):
        """checks actual version against stored version as 'Ma.Mi.Pa' and checks if updates needed"""
        #read version from stored configuration
        ConfVersion = getConfigItem("plugin version", "0.0.0")
        Domoticz.Log("Starting version: " + version )
        logging.info("Starting version: " + version )
        MaCurrent,MiCurrent,PaCurrent = version.split('.')
        MaConf,MiConf,PaConf = ConfVersion.split('.')
        logging.debug("checking versions: current '{0}', config '{1}'".format(version, ConfVersion))
        can_continue = True
        if int(MaConf) < int(MaCurrent):
            Domoticz.Log("Major version upgrade: {0} -> {1}".format(MaConf,MaCurrent))
            logging.info("Major version upgrade: {0} -> {1}".format(MaConf,MaCurrent))
            #add code to perform MAJOR upgrades
            if int(MaConf) < 4:
                can_continue = self.updateToEx()
        elif int(MiConf) < int(MiCurrent):
            Domoticz.Debug("Minor version upgrade: {0} -> {1}".format(MiConf,MiCurrent))
            logging.debug("Minor version upgrade: {0} -> {1}".format(MiConf,MiCurrent))
            #add code to perform MINOR upgrades
        elif int(PaConf) < int(PaCurrent):
            Domoticz.Debug("Patch version upgrade: {0} -> {1}".format(PaConf,PaCurrent))
            logging.debug("Patch version upgrade: {0} -> {1}".format(PaConf,PaCurrent))
            #add code to perform PATCH upgrades, if any
        if ConfVersion != version and can_continue:
            #store new version info
            self._setVersion(MaCurrent,MiCurrent,PaCurrent)
        return can_continue

    def updateToEx(self):
        """routine to check if we can update to the Domoticz extended plugin framework"""
        if len(Devices)>0:
            Domoticz.Error("Devices are present. Please upgrade them before upgrading to this version!")
            Domoticz.Error("Plugin will now exit but will be enabled on next start")
            self._setVersion("4","0","0")
            return False
        else:
            return True

    def _setVersion(self, major, minor, patch):
        #set configs
        logging.debug("Setting version to {0}.{1}.{2}".format(major, minor, patch))
        setConfigItem(Key="MajorVersion", Value=major)
        setConfigItem(Key="MinorVersion", Value=minor)
        setConfigItem(Key="patchVersion", Value=patch)
        setConfigItem(Key="plugin version", Value="{0}.{1}.{2}".format(major, minor, patch))

global _plugin
_plugin = GoodWeSEMSPlugin()

def calculateNewEnergy(Device, Unit, inputPower):
    try:
        #read power currently on display (comes from previous update) in Watt and energy counter uptill now in Wh
        previousPower,currentCount = Devices[Device].Units[Unit].sValue.split(";") 
    except:
        #in case no values there, just assume zero
        previousPower = 0 #Watt
        currentCount = 0 #Wh
    dt_format = "%Y-%m-%d %H:%M:%S"
    dt_string = Devices[Device].Units[Unit].LastUpdate
    if len(dt_string) > 0:
        lastUpdateDT = datetime.fromtimestamp(time.mktime(time.strptime(dt_string, dt_format)))
    else:
        lastUpdateDT = datetime.now()
    elapsedTime = datetime.now() - lastUpdateDT
    logging.debug("Test power, previousPower: {}, last update: {:%Y-%m-%d %H:%M}, elapsedTime: {}, elapsedSeconds: {:6.2f}".format(previousPower, lastUpdateDT, elapsedTime, elapsedTime.total_seconds()))
    
    #average current and previous power (Watt) and multiply by elapsed time (hour) to get Watt hour
    previousPower = str(previousPower).replace("w","").replace("W","")
    newCount = round(((float(previousPower) + inputPower ) / 2) * elapsedTime.total_seconds()/3600,2)
    newCounter = newCount + float(currentCount) #add the amount of energy since last update to the already logged energy
    logging.debug("Test power, previousPower: {}, currentCount: {:6.2f}, newCounter: {:6.2f}, added: {:6.2f}".format(previousPower, float(currentCount), newCounter, newCount))
    return newCounter

def onStart():
    global _plugin
    _plugin.onStart()

def onStop():
    global _plugin
    _plugin.onStop()

def onCommand(DeviceID, Unit, Command, Level, Color):
    global _plugin
    _plugin.onCommand(DeviceID, Unit, Command, Level, Color)

def onNotification(Name, Subject, Text, Status, Priority, Sound, ImageFile):
    global _plugin
    _plugin.onNotification(Name, Subject, Text, Status, Priority, Sound, ImageFile)

def onHeartbeat():
    global _plugin
    _plugin.onHeartbeat()

# Generic helper functions
def LogMessage(Message):
    if Parameters["Mode6"] == "File":
        f = open(Parameters["HomeFolder"] + "http.html", "w")
        f.write(Message)
        f.close()
        Domoticz.Log("File written")
        logging.info("File written")

def DumpConfigToLog():
    Domoticz.Debug("Parameters count: " + str(len(Parameters)))
    for x in Parameters:
        if Parameters[x] != "":
            Domoticz.Debug("Parameter: '" + x + "':'" + str(Parameters[x]) + "'")
    Domoticz.Debug("Device count: " + str(len(Devices)))
    for DeviceName in Devices:
        Device = Devices[DeviceName]
        Domoticz.Debug("Device:       '" + str(Device) + "'")
        for UnitNo in Device.Units:
            Unit = Device.Units[UnitNo]
            Domoticz.Debug(" - Unit:       '" + str(Unit) + "'")

    return

def DumpHTTPResponseToLog(httpDict):
    if isinstance(httpDict, dict):
        logging.debug("HTTP Details (" + str(len(httpDict)) + "):")
        for x in httpDict:
            if isinstance(httpDict[x], dict):
                logging.debug("--->'" + x + " (" + str(len(httpDict[x])) + "):")
                for y in httpDict[x]:
                    logging.debug("------->'" + y + "':'" + str(httpDict[x][y]) + "'")
            else:
                logging.debug("--->'" + x + "':'" + str(httpDict[x]) + "'")

def UpdateDevice(Device, Unit, nValue, sValue, AlwaysUpdate=False):
    # Make sure that the Domoticz device still exists (they can be deleted) before updating it
    if (Device in Devices):
        logging.debug("Updating device '"+Devices[Device].Units[Unit].Name+ "' with current sValue '"+Devices[Device].Units[Unit].sValue+"' to '" +sValue+"'")
        if (Devices[Device].Units[Unit].nValue != nValue) or (Devices[Device].Units[Unit].sValue != sValue) or AlwaysUpdate:
            #try:
                Devices[Device].Units[Unit].nValue = nValue
                Devices[Device].Units[Unit].sValue = sValue
                Devices[Device].Units[Unit].Update()
                
                logging.debug("Update "+str(nValue)+":'"+str(sValue)+"' ("+Devices[Device].Units[Unit].Name+")")
            # except:
                # Domoticz.Error("Update of device failed: "+str(Unit)+"!")
                # logging.error("Update of device failed: "+str(Unit)+"!")
    return

# Configuration Helpers
def getConfigItem(Key=None, Default={}):
   Value = Default
   try:
       Config = Domoticz.Configuration()
       if (Key != None):
           Value = Config[Key] # only return requested key if there was one
       else:
           Value = Config      # return the whole configuration if no key
   except KeyError:
       Value = Default
   except Exception as inst:
       Domoticz.Error("Domoticz.Configuration read failed: '"+str(inst)+"'")
   return Value
   
def setConfigItem(Key=None, Value=None):
    Config = {}
    if type(Value) not in (str, int, float, bool, bytes, bytearray, list, dict):
        Domoticz.Error("A value is specified of a not allowed type: '" + str(type(Value)) + "'")
        return Config
    try:
       Config = Domoticz.Configuration()
       if (Key != None):
           Config[Key] = Value
       else:
           Config = Value  # set whole configuration if no key specified
       Config = Domoticz.Configuration(Config)
    except Exception as inst:
       Domoticz.Error("Domoticz.Configuration operation failed: '"+str(inst)+"'")
    return Config
