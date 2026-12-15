#!/usr/bin/env python3
"""Static contract audit for the ChronAura PCM/DSD realtime handoff paths."""
from pathlib import Path
import re,sys
ROOT=Path(__file__).resolve().parents[1]
def body(src,marker,last=False):
    i=src.rfind(marker) if last else src.find(marker)
    if i<0:raise ValueError(f'missing function marker: {marker}')
    a=src.find('{',i)
    if a<0:raise ValueError(f'missing body: {marker}')
    depth=0
    for j in range(a,len(src)):
        if src[j]=='{':depth+=1
        elif src[j]=='}':
            depth-=1
            if depth==0:return src[a+1:j]
    raise ValueError(f'unclosed body: {marker}')
def require_clean(label,text,patterns):
    found=[p for p in patterns if re.search(p,text,re.I|re.S)]
    if found:raise AssertionError(f'{label}: forbidden constructs {found}')

def main():
    dsp=(ROOT/'dsp-evolution/src/dsp.hpp').read_text()
    stream=(ROOT/'dsp-evolution/src/dsd_stream.hpp').read_text()
    engine=(ROOT/'dsp-evolution/src/chronaura.cpp').read_text()
    forbidden=[r'lock_guard',r'unique_lock',r'lock\s*\(',r'try_to_lock',r'condition_variable',r'\bnew\b',r'\bdelete\b',r'malloc\s*\(',r'free\s*\(',r'fprintf\s*\(',r'fwrite\s*\(',r'ofstream',r'ifstream',r'sleep_for']
    require_clean('Dsp::service',body(dsp,'void service(bool silent) noexcept'),forbidden)
    require_clean('Dsp::process_impl',body(dsp,'int process_impl(const Input* in, int n, Output* out, double input_scale)'),forbidden)
    require_clean('Dsp::process_normalized(double)',body(dsp,'int process_normalized(const double* in, int n, double* out)'),forbidden)
    require_clean('Dsp::process_normalized(int32)',body(dsp,'int process_normalized(const double* in, int n, int32_t* out)'),forbidden)
    require_clean('note_err',body(engine,'static void note_err(const char* where, int e) noexcept',last=True),forbidden+[r'std::string'])
    require_clean('capture_loop',body(engine,'static void capture_loop('),[r'\blogmsg\s*\(' ,r'lock_guard',r'unique_lock',r'\bnew\b',r'\bdelete\b',r'ofstream',r'fprintf\s*\('])
    for marker in ('static bool write_all_s16(', 'static bool write_all_pcm(', 'static bool write_all_dop('):
        require_clean(marker,body(engine,marker),[r'\blogmsg\s*\(',r'lock_guard',r'unique_lock',r'\bnew\b',r'\bdelete\b',r'ofstream',r'fprintf\s*\('])
    require_clean('publish lambda',body(engine,'auto publish = [&](bool force)'),[r'lock_guard',r'unique_lock',r'try_to_lock',r'\blogmsg\s*\(',r'ofstream',r'fprintf\s*\(',r'std::string\s+'])
    dop=body(stream,'bool process_block(const double* input, size_t input_frames, std::vector<uint8_t>& packed, std::string& err)',last=True)
    if 'packed_bytes>packed.capacity()' not in dop:raise AssertionError('DoP output capacity precondition missing')
    if 'candidate_l_.capacity()<bit_count' not in dop:raise AssertionError('DSD candidate workspace capacity precondition missing')
    legacy=body(stream,'bool process_block(const double* input, size_t input_frames, std::vector<uint8_t>& packed, std::string& err)',last=False)
    if 'reserve_add + 16U > packed.capacity()' not in legacy:raise AssertionError('legacy DSD output capacity precondition missing')
    if 'cx.snapshots.producer_acquire()' not in engine:raise AssertionError('POD SPSC telemetry publication missing')
    if 'drain_rt_logs();' not in engine:raise AssertionError('deferred RT log drain missing')
    print('PASS realtime static audit: DSP service/process, capture, PCM/DoP writers, telemetry and deferred logs')
    print('NOTE: audio backend write/wait remains intentional sink I/O; no diagnostic file/stdio I/O is performed in capture/DSP producers.')
    return 0
if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as e:print(f'FAIL realtime static audit: {e}',file=sys.stderr);raise SystemExit(1)
