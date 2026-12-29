"""App-only OpenAI extension metadata. No file, grant or command settings."""
import control

READ="accelerator_settings_read"
UPDATE="accelerator_settings_update"
OPEN="open_accelerator_dashboard"
CAP={"openai/settings":dict(readTool=READ,updateTool=UPDATE)}
GROUPS={
    "Local processing":{
        "mode":dict(type="string",title="Operating mode",enum=["auto","local-first","smart","max","hybrid","cloud"]),
        "reasoning":dict(type="string",title="Reasoning",enum=["auto","low","medium","high"]),
        "keep_alive":dict(type="integer",title="Keep alive in seconds",minimum=1,maximum=3600),
        "idle":dict(type="boolean",title="Release when idle")},
    "Dashboard and reporting":{
        "theme":dict(type="string",title="Appearance",enum=["system","light","dark"]),
        "refresh":dict(type="integer",title="Refresh interval in seconds",minimum=2,maximum=120),
        "turn_reports":dict(type="boolean",title="Record numeric task reports after hook review"),
        "turn_notice":dict(type="boolean",title="Show a summary at the end of a task")}}
FIELDS={k:v for g in GROUPS.values() for k,v in g.items()}


def read(values):
    layout=[dict(kind="group",title="Codex Local Accelerator",items=[
        dict(kind="tool",tool=OPEN,description="Projects, models, activity and maintenance")])]
    layout.extend(dict(kind="group",title=name,items=[dict(kind="property",property=k) for k in group])
                  for name,group in GROUPS.items())
    effective={k:values.get(k,control.DEFAULTS[k]) for k in FIELDS}
    effective["mode"]=values.get("mode","smart")
    return dict(schema=dict(type="object",properties=FIELDS),values=effective,layout=layout)


def register(catalog,tool):
    launch=catalog[OPEN]
    launch["title"]="Open Local Accelerator"
    launch["_meta"]["openai/ui"]=dict(entrypoints=[dict(type="global"),dict(type="thread")])
    for name in (READ,UPDATE):
        entry=tool(name,"Plugin preferences. Interactive settings only.")
        entry["_meta"]={"ui":{"visibility":["app"]}}
        entry["annotations"]={"readOnlyHint":name==READ,"openWorldHint":False}
        properties={"values":{"type":"object"}}
        if name==READ:
            properties.update(schema=dict(type="object"),layout=dict(type="array",items=dict(type="object")))
        else:
            entry["inputSchema"].update(required=["set"],properties={"set":dict(
                type="object",properties=FIELDS,additionalProperties=False,minProperties=1)})
        entry["outputSchema"]=dict(type="object",properties=properties,required=list(properties))
        catalog[name]=entry


def settings(panel, name, args, authorize=None):
    worker,rev=panel.worker()
    if not worker.values.get("native_ui",True):
        raise ValueError("Enable native controls in the browser dashboard and reopen Codex.")
    if name==READ:
        return read(worker.values)
    changes=args["set"]
    if not changes:
        raise ValueError("No preference selected")
    control.validate(changes,set(FIELDS))
    changed={k:v for k,v in changes.items() if v!=read(worker.values)["values"][k]}
    if changed:
        prompt=panel.permission(worker,"settings",changed)
        if authorize:
            authorize(prompt,rev)
        else:
            panel.confirm_preferences(prompt)
        worker.current()
        control.save(panel.state,rev,"settings",changed)
    return dict(values=read(control.load(panel.state)[0])["values"])
