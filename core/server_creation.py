#import ansible_runner
import libvirt
import random
import subprocess
import os
import asyncio
import time
from concurrent.futures import ThreadPoolExecutor

host_ip = "192.168.1.171"
conn_uri = f"qemu+tcp://{host_ip}/system"
conn = libvirt.open(conn_uri)
template_disk1 = "/var/lib/libvirt/images/gns3vm-disk1-template.qcow2"
template_disk2 = "/var/lib/libvirt/images/gns3vm-disk2-template.qcow2"

def create_image(conn, student_id: str):
    
    #try:
    pool = conn.storagePoolLookupByName('default')
    
    # Clone disk1
    template_vol1 = pool.storageVolLookupByName('gns3vm-disk1-template.qcow2')
    clone1_xml = f"""
    <volume>
        <name>{student_id}-disk1.qcow2</name>
        <capacity>0</capacity>
        <target>
            <format type='qcow2'/>
        </target>
        <backingStore>
            <path>{template_disk1}</path>
            <format type='qcow2'/>
        </backingStore>
    </volume>
    """
    pool.createXML(clone1_xml, 0)
    
    # Clone disk2
    template_vol2 = pool.storageVolLookupByName('gns3vm-disk2-template.qcow2')
    clone2_xml = f"""
    <volume>
        <name>{student_id}-disk2.qcow2</name>
        <capacity>0</capacity>
        <target>
            <format type='qcow2'/>
        </target>
        <backingStore>
            <path>{template_disk2}</path>
            <format type='qcow2'/>
        </backingStore>
    </volume>
    """
    pool.createXML(clone2_xml, 0)
    
    print(f"Created linked clone disks for {student_id}")
    #finally:
        #conn.close()
    
def create_mac() -> str:
    return "52:54:00:%02x:%02x:%02x" % (
        random.randint(0x00, 0xFF),
        random.randint(0x00, 0xFF),
        random.randint(0x00, 0xFF)
    )

def create_xml(mac: str, student_id: str):
    return f"""
        <domain type='kvm'>
        <name>{student_id}</name>
        <memory unit='MiB'>1024</memory>
        <vcpu>4</vcpu>

        <os>
            <type arch='x86_64'>hvm</type>
            <boot dev='hd'/>
        </os>

        <features>
            <acpi/>
            <apic/>
            <pae/>
        </features>

        <devices>

            <!-- Disk 1 -->
            <disk type='file' device='disk'>
            <driver name='qemu' type='qcow2'/>
            <source file='/var/lib/libvirt/images/{student_id}-disk1.qcow2'/>
            <target dev='vda' bus='virtio'/>
            </disk>

            <!-- Disk 2 -->
            <disk type='file' device='disk'>
            <driver name='qemu' type='qcow2'/>
            <source file='/var/lib/libvirt/images/{student_id}-disk2.qcow2'/>
            <target dev='vdb' bus='virtio'/>
            </disk>

            <!-- Network interface -->
            <interface type='bridge'>
            <mac address='{mac}'/>
            <source bridge='br0'/>
            <model type='virtio'/>
            </interface>

            <!-- Console -->
            <console type='pty'>
            <target type='serial' port='0'/>
            </console>

            <!-- QEMU Guest Agent channel -->
            <channel type='unix'>
            <target type='virtio' name='org.qemu.guest_agent.0'/>
            </channel>
            <graphics type='vnc' port='-1' autoport='yes' listen='0.0.0.0'/>
        </devices>
        </domain>

        """


def create_vm(conn, xml: str, student_id: str) -> str:
    dom = conn.defineXML(xml)
    dom.create()
    print(f"VM {student_id} created, waiting for guest agent...")
    
    # Wait for guest agent to be ready (up to 120 seconds)
    for attempt in range(60):
        try:
            time.sleep(2)
            dom = conn.lookupByName(student_id)
            ifaces = dom.interfaceAddresses(libvirt.VIR_DOMAIN_INTERFACE_ADDRESSES_SRC_AGENT, 0)
            
            # Look for eth0 or any interface with an IP
            for name, val in ifaces.items():
                if name == "eth0" and val['addrs']:
                    for addr in val['addrs']:
                        if addr['type'] == 0:  # IPv4
                            print(f"Found IP {addr['addr']} for {student_id}")
                            return addr['addr']
        except libvirt.libvirtError as e:
            # Guest agent not ready yet
            if attempt % 10 == 0:
                print(f"Waiting for guest agent on {student_id}... ({attempt * 2}s)")
            continue
    
    raise TimeoutError(f"Guest agent did not respond for {student_id} after 120 seconds")

executor = ThreadPoolExecutor()

async def generate_server(student_id: str) -> str:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(executor, _run_generate_server, student_id)

def _run_generate_server(student_id: str) -> str:
    conn = libvirt.open(conn_uri)
    try:
        create_image(conn, student_id)
        mac = create_mac()
        xml = create_xml(mac, student_id)
        ip = create_vm(conn, xml, student_id)
        return ip
    finally:
        conn.close()



'''async def create_golden_clone(student_id: str, student_number: int) -> str:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(executor, _run_ansible, student_id, student_number)

def _run_ansible(student_id: str, student_number: int) -> str: 
    current_dir = os.path.dirname(os.path.abspath(__file__)) 
    playbook_path = os.path.join(current_dir, "golden_clone.yaml") 
 
    private_data_dir = os.path.join(current_dir, "runner_data") 
    os.makedirs(private_data_dir, exist_ok=True) 
 
    runner = ansible_runner.run( 
        private_data_dir=private_data_dir, 
        playbook=playbook_path, 
        extravars={ 
            "student_id": student_id, 
            "student_number": student_number, 
        } 
    ) 
 
    if runner.status != "successful":
        raise RuntimeError(f"Ansible playbook failed: {runner.status}")
    
    # Parse events to find the IP address
    ip = None
    for event in runner.events:
        if event.get("event") == "runner_on_ok":
            event_data = event.get("event_data", {})
            # Look for the task that set new_vm_ip
            if event_data.get("task") == "Set primary IP address":
                ansible_facts = event_data.get("res", {}).get("ansible_facts", {})
                ip = ansible_facts.get("new_vm_ip")
                if ip:
                    break
    
    if not ip:
        raise RuntimeError("No IP address found in playbook events")
    
    del runner 
    return ip'''
