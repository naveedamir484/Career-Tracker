import gradio as gr

with gr.Blocks() as demo:
    with gr.Tabs():
        with gr.Tab("Tab 1"):
            gr.Markdown("Hello")
        with gr.Tab("Tab 2"):
            gr.Dataframe(
                headers=["A", "B"],
                datatype=["str", "str"],
                column_widths=["100%", "0%"],
                value=[["hi", "there"]]
            )

demo.launch(server_port=7861)
