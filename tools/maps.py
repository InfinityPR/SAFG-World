"""Import reviewed converter tables as data. Uploaded Lua is NEVER executed."""
import hashlib,io,json,math,re,subprocess,warnings
from pathlib import Path
import xml.etree.ElementTree as ET
from publish import require,data_file,KEY,HEX,lua,verify_merge
from PIL import Image
LIMITS={2:75,3:100,4:150,5:200,6:250,7:300}
MATERIAL_IMAGE_LIMIT=512*1024
MATERIAL_TOTAL_LIMIT=4*1024*1024

def material_files(folder,spec,objects):
    """Fixed texture replacements only; uploaded FX/Lua never becomes code."""
    materials=spec.get('materials',[])
    require(isinstance(materials,list)and len(materials)<=32,'Use at most 32 base material bindings')
    images={};descriptors={};assigned=set();total=0
    for binding in materials:
        require(isinstance(binding,dict)and set(binding)=={'objects','texture','image'},'Each material needs objects, texture and image')
        texture=binding['texture'];indices=binding['objects'];name=binding['image']
        require(isinstance(texture,str)and re.fullmatch(r'[A-Za-z0-9_.-]{1,64}',texture),'Base material texture names must be exact (no wildcards)')
        require(isinstance(indices,list)and 1<=len(indices)<=256,'Use 1-256 object row numbers per material')
        require(all(type(i)is int and 1<=i<=len(objects)for i in indices)and len(set(indices))==len(indices),'Material object indices must reference distinct exported object rows (starting at 1)')
        for i in indices:
            key=(i,texture.lower());require(key not in assigned,'Duplicate material target on object row '+str(i));assigned.add(key)
        require(len(assigned)<=256,'At most 256 object/texture replacements per base')
        # Validate even previously seen names before using them as dictionary keys.
        require(isinstance(name,str)and re.fullmatch(r'[A-Za-z0-9_-]+\.(?:png|dds)',name),'Use plain PNG/DDS image filenames in the base folder')
        if name in images:continue
        require(len(images)<8,'At most eight images per base')
        content=data_file(folder,name,{'.png','.dds'},MATERIAL_IMAGE_LIMIT)
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content))as decoded:
                require(decoded.format in ('PNG','DDS'),'Base images must be PNG or DDS')
                width,height=decoded.size
                require(1<=width<=512 and 1<=height<=512,'Base textures must be at most 512x512')
                require(getattr(decoded,'n_frames',1)==1,'Animated image files are not supported')
                decoded.load()
        total+=len(content);require(total<=MATERIAL_TOTAL_LIMIT,'Base texture files must total at most 4 MiB')
        images[name]=content;descriptors[name]={'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest(),'width':width,'height':height}
    return images,descriptors
TOKEN=re.compile(r'\s+|--\[\[.*?\]\]|--[^\n]*|[{},;]|true\b|false\b|[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?',re.S)
def table(source,name,required=False):
    found=list(re.finditer(r'\blocal\s+'+name+r'\s*=\s*\{',source))
    require(len(found)<=1,'Duplicate '+name+' table')
    if not found:
        require(not required,'Missing local '+name+' table');return []
    position=found[0].end()-1
    def token():
        nonlocal position
        while True:
            match=TOKEN.match(source,position)
            require(match is not None,'Only literal numeric/boolean arrays are allowed in '+name)
            value=match.group();position=match.end()
            if value.isspace()or value.startswith('--'):continue
            return value
    def array(depth=0):
        require(depth<=1,'Nested object fields are not supported')
        result=[];value=token()
        while value!='}':
            if value=='{':result.append(array(depth+1))
            elif value in ('true','false'):result.append(value=='true')
            else:
                require(value not in (',',';','}'),'Malformed table')
                n=float(value);require(math.isfinite(n),'Non-finite map coordinate')
                result.append(int(n)if n.is_integer()else n)
            value=token()
            if value in (',',';'):value=token()
            else:require(value=='}','Missing table separator')
        return result
    require(token()=='{','Malformed table')
    return array()
def number(v,low,high,integer=False):
    return type(v)in(int,float)and math.isfinite(v)and low<=v<=high and(not integer or v%1==0)
def parse_map(content):
    source=content.decode('utf-8-sig')
    objects=table(source,'objects',True);removals=table(source,'removals')
    require(0<len(objects)<=4000 and len(removals)<=512,'Use 1-4000 objects and at most 512 removals')
    for row in objects:
        require(isinstance(row,list)and 7<=len(row)<=15,'Invalid object columns')
        require(number(row[0],1,19999,True),'Invalid object model')
        require(all(number(row[i],-3000,3000)for i in(1,2))and number(row[3],-100,2000),'Invalid object position')
        require(all(number(row[i],-360,360)for i in(4,5,6)),'Invalid object rotation')
        if len(row)>7:require(number(row[7],.05,10),'Invalid scale')
        for i in(8,9,10,14):
            if len(row)>i:require(type(row[i])is bool,'Object flags must be booleans')
        for i,maximum in((11,255),(12,255),(13,65535)):
            if len(row)>i:require(number(row[i],0,maximum,True),'Invalid alpha/world')
    for row in removals:
        require(isinstance(row,list)and len(row)==6,'Invalid removal columns')
        require(number(row[0],1,19999,True)and number(row[1],.01,150),'Removal radius must be at most 150m')
        require(all(number(row[i],-3000,3000)for i in(2,3))and number(row[4],-100,2000)and number(row[5],-1,255,True),'Invalid removal coordinates')
    return dict(objects=objects,removals=removals)
def validate_maps(world):
    root=Path(world)/'bases';result={}
    if not root.exists():return result
    require(root.is_dir()and not root.is_symlink(),'Invalid bases directory')
    for folder in sorted(root.iterdir()):
        if folder.name=='README.md':continue
        # Old documentation-only organization folders are not releases.
        require(folder.is_dir()and not folder.is_symlink()and KEY.fullmatch(folder.name),'Use bases/<immutable-release-key> folders')
        spec=json.loads(data_file(folder,'request.json',{'.json'},16384))
        require(isinstance(spec,dict)and {'organization','github','level','map'}<=set(spec)and set(spec)<={'organization','github','level','map','materials'},'Invalid base request schema')
        require(isinstance(spec['organization'],str)and re.fullmatch(r"[A-Za-z0-9 _.'-]{1,64}",spec['organization']),'Invalid organization name')
        require(type(spec['level'])is int and spec['level']in LIMITS,'Base level must be 2-7')
        require(isinstance(spec['github'],str)and re.fullmatch(r'https://github\.com/InfinityPR/SAFG-World/pull/[1-9][0-9]*',spec['github']),'Use the SAFG-World submission PR URL')
        content=data_file(folder,spec['map'],{'.lua'},LIMITS[spec['level']]*1024)
        data=parse_map(content)
        metadata={**spec,'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()}
        images,descriptors=material_files(folder,spec,data['objects'])
        if spec.get('materials'):
            metadata['materialAssets']=descriptors
        fingerprint=hashlib.sha256(json.dumps(metadata,sort_keys=True).encode()).hexdigest()
        result[folder.name]=(metadata,data,content,fingerprint)
    require(len(result)<=256,'Too many base releases')
    require(sum(a['bytes']for meta,_,_,_ in result.values()for a in meta.get('materialAssets',{}).values())<=64*1024*1024,'Base texture catalogue must be at most 64 MiB')
    return result
def publish_maps(world,resource,verify_github=False):
    resource=Path(resource);statefile=resource/'world-bases.json'
    previous=json.loads(statefile.read_text())if statefile.exists()else {}
    releases=validate_maps(world);require(set(previous)<=set(releases),'Base releases cannot be deleted')
    catalog={};state={};assets={}
    for key,(meta,data,content,fingerprint)in releases.items():
        images,_=material_files(Path(world)/'bases'/key,meta,data['objects'])
        old=previous.get(key);require(not old or old['fingerprint']==fingerprint,'Base release keys are immutable: '+key)
        if old:commit=old['commit']
        else:
            if verify_github:verify_merge(Path(world),key,meta,{meta['map']:content,**images},'bases')
            commit=subprocess.check_output(['git','-C',str(world),'log','-1','--format=%H','--','bases/'+key],text=True).strip()
        require(HEX.fullmatch(commit),'Commit base source first')
        path='world_bases/'+key+'.json';payload=json.dumps(data,separators=(',',':')).encode()
        catalog[key]={**meta,'path':path,'commit':commit,'dataHash':hashlib.sha256(payload).hexdigest()}
        if images:
            catalog[key]['materialAssets']={name:{**meta['materialAssets'][name],'path':'world_bases/'+key+'/'+name}for name in images}
            for name,image in images.items():assets['world_bases/'+key+'/'+name]=image
        state[key]={'fingerprint':fingerprint,'commit':commit};assets[path]=payload
    tree=ET.parse(resource/'meta.xml')
    for node in list(tree.getroot().findall('file')):
        if(node.get('src')or'').startswith('world_bases/'):tree.getroot().remove(node)
    for path,content in assets.items():
        destination=resource/path
        require(not destination.is_symlink()and not destination.parent.is_symlink()and not(resource/'world_bases').is_symlink(),'No output symlinks')
        destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes(content)
        ET.SubElement(tree.getroot(),'file',{'src':path,'download':'false'})
    (resource/'world_bases_catalog.lua').write_text('-- Generated reviewed map data only.\nSAFGWorldBases='+lua(catalog)+'\n',encoding='utf-8')
    statefile.write_text(json.dumps(state,sort_keys=True,indent=2)+'\n')
    ET.indent(tree,space=' ');tree.write(resource/'meta.xml',encoding='unicode')
    print('Imported',len(catalog),'reviewed base data releases (no uploaded code executed).')
