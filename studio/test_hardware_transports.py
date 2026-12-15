import unittest
from unittest.mock import patch
import hardware_advisor as ha

class HardwareTransportTests(unittest.TestCase):
    def test_inventory_shape_read_only(self):
        facts=ha.transport_facts('[ 0] USB Audio', '00-00: USB Audio',
                                 {'stdout':'card 0: USB Audio'}, {'stdout':''})
        self.assertIn('i2c_control',facts)
        self.assertIn('i2s_audio',facts)
        self.assertIn('aes3_aes_ebu',facts)
        self.assertIn('safe_policy',facts['i2c_control'])

    def test_i2c_is_not_an_audio_transport(self):
        config={'path_mode':'fir','output_mode':'pcm','digital_transport':'i2c'}
        with patch.object(ha,'cpu_facts',return_value={'model':'test','architecture':'x86_64','logical_cpus':2,'allowed_cpus':[0,1], 'isa':{'sse2':True,'ssse3':True,'sse4.1':True,'sse4.2':True,'avx':False,'avx2':False,'fma':False}}), \
             patch.object(ha,'device_facts',return_value={'proc_cards':'x','proc_pcm':'x','aplay':{},'arecord':{},'dev_snd':True,'formats':'unknown','transports':{'i2c_control':{'status':'adapter_present'},'i2s_audio':{'status':'not_exposed_or_unknown'},'aes3_aes_ebu':{'status':'not_exposed_or_unknown'}}}), \
             patch.object(ha,'_memory_facts',return_value={}):
            result=ha.advise(config)
        self.assertEqual(next(x for x in result['checks'] if x['id']=='digital-transport')['state'],'incompatible')

    def test_i2s_request_requires_driver_evidence(self):
        with patch.object(ha,'cpu_facts',return_value={'model':'test','architecture':'x86_64','logical_cpus':2,'allowed_cpus':[0,1], 'isa':{'sse2':True,'ssse3':True,'sse4.1':True,'sse4.2':True,'avx':False,'avx2':False,'fma':False}}), \
             patch.object(ha,'device_facts',return_value={'proc_cards':'x','proc_pcm':'x','aplay':{},'arecord':{},'dev_snd':True,'formats':'unknown','transports':{'i2c_control':{'status':'not_exposed'},'i2s_audio':{'status':'not_exposed_or_unknown'},'aes3_aes_ebu':{'status':'not_exposed_or_unknown'}}}), \
             patch.object(ha,'_memory_facts',return_value={}):
            result=ha.advise({'path_mode':'fir','output_mode':'pcm','digital_transport':'i2s'})
        self.assertEqual(next(x for x in result['checks'] if x['id']=='digital-transport')['state'],'incompatible')

if __name__=='__main__': unittest.main()
