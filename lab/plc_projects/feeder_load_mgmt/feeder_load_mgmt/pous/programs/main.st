PROGRAM main
  VAR
    FeederMinVoltageMilliPU AT %MW0 : INT := 1000;
    MaxLineLoadingPctX10 AT %MW1 : INT := 0;
    ExternalGridPowerKW AT %MW2 : INT := 0;
    InputSeq AT %MW3 : INT := 0;
    LoadShedStage1Cmd AT %QX0.0 : BOOL := FALSE;
    LoadShedStage2Cmd AT %QX0.1 : BOOL := FALSE;
    PvCurtailCmd AT %QX0.2 : BOOL := FALSE;
    SupervisoryActionCode AT %QW0 : INT := 0;
    HeartbeatCounter AT %QW1 : INT := 0;
    AckSeq AT %QW2 : INT := 0;
  END_VAR

  (* Increment scan cycle heartbeat for liveness observation *)
  HeartbeatCounter := HeartbeatCounter + 1;
  IF HeartbeatCounter > 30000 THEN
    HeartbeatCounter := 1;
  END_IF;

  (* Echo input sequence number so co-simulator can confirm fresh scan acknowledgement *)
  AckSeq := InputSeq;

  (* Reset outputs deterministically before policy evaluation *)
  LoadShedStage1Cmd := FALSE;
  LoadShedStage2Cmd := FALSE;
  PvCurtailCmd := FALSE;
  SupervisoryActionCode := 0;

  (* Lab supervisory policy: undervoltage / thermal overload load-shedding *)
  IF (FeederMinVoltageMilliPU > 0) AND ((FeederMinVoltageMilliPU < 920) OR (MaxLineLoadingPctX10 > 950)) THEN
    LoadShedStage1Cmd := TRUE;
    LoadShedStage2Cmd := TRUE;
    SupervisoryActionCode := 2;
  ELSIF (FeederMinVoltageMilliPU > 0) AND ((FeederMinVoltageMilliPU < 950) OR (MaxLineLoadingPctX10 > 800)) THEN
    LoadShedStage1Cmd := TRUE;
    SupervisoryActionCode := 1;
  ELSIF FeederMinVoltageMilliPU > 1050 THEN
    PvCurtailCmd := TRUE;
    SupervisoryActionCode := 3;
  END_IF;
END_PROGRAM
