# fdoip/constants.py

class DoIPVersion:
    ISO_13400_2_2010 = 0x01
    ISO_13400_2_2012 = 0x02
    ISO_13400_2_2019 = 0x03

class PayloadType:
    # UDP Discovery
    GenericHeaderNegativeAcknowledge = 0x0000
    VehicleIdentificationRequest = 0x0001
    VehicleIdentificationRequestWithEID = 0x0002
    VehicleIdentificationRequestWithVIN = 0x0003
    VehicleAnnouncementMessage = 0x0004
    
    # TCP Connection
    RoutingActivationRequest = 0x0005
    RoutingActivationResponse = 0x0006
    AliveCheckRequest = 0x0007
    AliveCheckResponse = 0x0008
    
    # Diagnostic
    DiagnosticMessage = 0x8001
    DiagnosticMessagePositiveAck = 0x8002
    DiagnosticMessageNegativeAck = 0x8003

class RoutingActivationType:
    Default = 0x00
    WWH_OBD = 0x01
    CentralSecurity = 0x02

class RoutingResponseCode:
    UnknownSourceAddress = 0x00
    NoSocketAvailable = 0x01
    DifferingEdgeAuthentication = 0x02
    RejectedConfirmation = 0x03
    Success = 0x10
    MissingAuthentication = 0x11
    
class DiagnosticAckCode:
    Ack = 0x00
