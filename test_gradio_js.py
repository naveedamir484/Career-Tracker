import gradio as gr
import time

with gr.Blocks() as demo:
    t = gr.Textbox(elem_id='my-box', elem_classes='hidden-textbox')
    out = gr.Textbox()
    h = gr.HTML('''
    <button onclick="(function(){
        try {
            var el = document.querySelector('#my-box textarea, #my-box input');
            if(!el) { alert('element not found'); return; }
            el.value = 'hello ' + Math.random();
            el.dispatchEvent(new Event('input', {bubbles:true}));
        } catch(e) {
            alert('Error: ' + e.message);
        }
    })()">Click</button>
    <style>.hidden-textbox { display: none !important; }</style>
    ''')
    t.input(lambda x: x + ' received', inputs=t, outputs=out)

demo.launch(prevent_thread_lock=True)

import urllib.request
import json
import requests
time.sleep(2)

print("Server is running.")
