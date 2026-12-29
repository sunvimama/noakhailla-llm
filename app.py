import argparse
from src.inference import Session, options, export
from src.utils import message


def main():
    cfg, adapter = options(argparse.ArgumentParser())
    import gradio as gr
    session = Session(cfg, adapter)
    defaults = cfg["inference"]
    choices = {"Base": None}
    if adapter:
        choices[adapter.name] = adapter

    def settings(system, temp, top, penalty, length):
        return dict(defaults, system_prompt=system, temperature=temp, top_p=top,
                    repetition_penalty=penalty, max_new_tokens=int(length))

    def respond(text, history, mode, *controls):
        if not text.strip():
            yield history, "", history
            return
        if session.model is None or choices[mode] != session.adapter:
            session.switch(choices[mode])
        pending = history + [message("user", text)]
        yield pending, "", history
        answer = ""
        for chunk in session.reply(pending, settings(*controls)):
            answer += chunk
            result = pending + [message("assistant", answer)]
            yield result, "", result

    def download(history, *controls):
        return export(history, settings(*controls))

    with gr.Blocks(title="Noakhailla", analytics_enabled=False) as demo:
        gr.Markdown("# Noakhailla · " + cfg["model"])
        mode = gr.Radio(list(choices), value=list(choices)[-1], label="Model")
        chat = gr.Chatbot(height=410, **({"type": "messages"} if gr.__version__.startswith("5.") else {}))
        # Keep plain text separate from Gradio 6's structured display blocks.
        history = gr.State([])
        text = gr.Textbox(label="Your message", lines=1)
        with gr.Row():
            send = gr.Button("Send", variant="primary")
            reset = gr.Button("Reset")
            save = gr.Button("Export JSON")
        file = gr.File(label="Saved conversation", interactive=False)
        system = gr.Textbox(value=defaults["system_prompt"], label="System prompt")
        with gr.Row():
            temp = gr.Slider(0,2,defaults["temperature"],step=.05,label="Temperature")
            top = gr.Slider(.01,1,defaults["top_p"],step=.01,label="Top-p")
            penalty = gr.Slider(.5,2,defaults["repetition_penalty"],step=.01,label="Repetition penalty")
            length = gr.Slider(1,1024,defaults["max_new_tokens"],step=1,label="New tokens")
        controls = [system,temp,top,penalty,length]
        gr.on([text.submit, send.click], respond, [text,history,mode,*controls], [chat,text,history],
              concurrency_limit=1, concurrency_id="gpu")
        reset.click(lambda: ([], "", None, []), outputs=[chat,text,file,history], concurrency_id="gpu")
        mode.change(lambda: ([], None, []), outputs=[chat,file,history], concurrency_id="gpu")
        save.click(download, [history,*controls], file)
    demo.queue().launch(server_name="127.0.0.1", share=False, inbrowser=False)


if __name__ == "__main__":
    main()
