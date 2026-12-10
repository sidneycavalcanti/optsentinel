from app.connectors.hyperv import HyperVConnector
from app.connectors.proxmox import ProxmoxConnector
from app.connectors.vmware import VMwareConnector

# tipo da conexão -> classe do conector
CONNECTORS = {"vmware": VMwareConnector, "proxmox": ProxmoxConnector, "hyperv": HyperVConnector}
