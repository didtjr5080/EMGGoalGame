"""Blender-only asset build. Run with Build-QuestModel.ps1, never during training.

Uses Artec 3D's CC BY 4.0 scan, not the former procedural finger tubes.
Coordinates are metres, Y up, Z toward the other palm in the game hand frame.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import zipfile

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grip_pose import GRIP_STYLE, WRIST_FRACTION, grip_chains, hand_frame, palm_to_hand, skin_weights

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'emg_game/static/models/scanned_grip.json'
SOURCE = ROOT / 'reference/artec_arm/arm_stl.zip'
SOURCE_SHA = 'a6a6f063fc5a8f79c57abedca793674ca8acd376ae1698ae654e469905ffb0db'
SCALE = .0015
WRIST = np.array([-35., 55., -30.])
# MCP / PIP / DIP / tip, measured in the original scan's millimetre frame.
LANDMARKS = {
    'index': [(-28,147),(-34,181),(-36,207),(-37,226)],
    'middle': [(-57,154),(-66,191),(-74,220),(-79,241)],
    'ring': [(-78,148),(-91,178),(-99,206),(-101,224)],
    'little': [(-86,134),(-104,158),(-115,176),(-117,187)],
    'thumb': [(-15,100),(-5,125),(0,148),(0,166)],
}


def normalize(v):
    return v / np.linalg.norm(v)


def scan_data():
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_SHA:
        raise ValueError('Artec source archive hash mismatch; refusing to fit unmeasured landmarks.')
    with zipfile.ZipFile(SOURCE) as archive:
        raw = archive.read('arm stl/arm.stl')
    count = int.from_bytes(raw[80:84], 'little')
    if len(raw) != 84 + 50 * count:
        raise ValueError('Expected a binary STL.')
    dtype = np.dtype([('normal','<f4',3),('vertex','<f4',(3,3)),('attr','<u2')])
    triangles = np.frombuffer(raw, dtype=dtype, offset=84)['vertex']
    vertices, index = np.unique(triangles.reshape(-1,3), axis=0, return_inverse=True)
    up = normalize(np.array([-20.,80.,15.]))
    across = normalize(np.array([1.,0.,0.]) - up * up[0])
    basis = np.stack([across, up, np.cross(across, up)])
    points = {}
    for name, xy in LANDMARKS.items():
        chain = []
        for x, y in xy:
            region = vertices[(abs(vertices[:,0]-x)<9) & (abs(vertices[:,1]-y)<4)]
            if len(region) < 3:
                raise ValueError(f'No scan surface near {name}: {x}, {y}')
            chain.append([x,y,float(np.median(region[:,2]))])
        points[name] = (np.array(chain)-WRIST) @ basis.T * SCALE
    return (vertices-WRIST) @ basis.T * SCALE, index.reshape(-1,3), points


def mesh_object(name, vertices, faces):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices.tolist(), [], faces.tolist())
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    return obj


def select_only(obj):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def cut_wrist(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.bisect_plane(bm, geom=list(bm.verts)+list(bm.edges)+list(bm.faces),
                          dist=.00001, plane_co=(0,-.012,0), plane_no=(0,1,0), clear_inner=True)
    boundary = [edge for edge in bm.edges if edge.is_boundary]
    bmesh.ops.holes_fill(bm, edges=boundary, sides=0)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def pose_scan(obj, chains, side):
    targets, contacts = grip_chains(chains, side)
    targets={name:palm_to_hand(points,side) for name,points in targets.items()}
    chains={name:palm_to_hand(points,side) for name,points in chains.items()}
    for contact in contacts.values():
        contact['guide']=palm_to_hand(np.array([contact['guide']]),side)[0].tolist()
    rig_data = bpy.data.armatures.new(f'RIG-grip-{side}')
    rig = bpy.data.objects.new(f'RIG-grip-{side}',rig_data)
    bpy.context.collection.objects.link(rig)
    select_only(rig)
    bpy.ops.object.mode_set(mode='EDIT')
    palm = rig_data.edit_bones.new('palm')
    palm.head=(0,0,0);palm.tail=(0,.12,0)
    bones = [('palm',np.array(palm.head),np.array(palm.tail),None,None)]
    for name, chain in chains.items():
        parent = palm
        for j in range(3):
            bone_name = f'{name}_{j}'
            bone = rig_data.edit_bones.new(bone_name)
            bone.head=chain[j];bone.tail=chain[j+1];bone.parent=parent
            parent=bone
            bones.append((bone_name,chain[j],chain[j+1],targets[name][j],targets[name][j+1]))
    bpy.ops.object.mode_set(mode='OBJECT')
    vertices = np.array([v.co[:] for v in obj.data.vertices])
    weights = skin_weights(vertices, chains)
    for k, (name, *_rest) in enumerate(bones):
        group=obj.vertex_groups.new(name=name)
        for index in np.where(weights[:,k]>.0001)[0]:
            group.add([int(index)],float(weights[index,k]),'REPLACE')
    modifier=obj.modifiers.new('Scan finger armature','ARMATURE');modifier.object=rig
    modifier.use_deform_preserve_volume=True
    for name, start, end, target_start, target_end in bones[1:]:
        rest=rig_data.bones[name].matrix_local.copy()
        rotation=Vector(end-start).rotation_difference(Vector(target_end-target_start)).to_matrix().to_4x4()
        rig.pose.bones[name].matrix=Matrix.Translation(Vector(target_start)) @ rotation @ Matrix.Translation(-Vector(start)) @ rest
        bpy.context.view_layer.update()
    editable=obj.copy();editable.data=obj.data.copy();editable.name=f'GEO-editable-scan-{side}'
    bpy.context.collection.objects.link(editable)
    editable.hide_render=True;editable.hide_set(True)
    select_only(obj)
    bpy.ops.object.modifier_apply(modifier=modifier.name)
    # Retain the rig in the review .blend, but hide it from the asset preview.
    rig.hide_render=True;rig.hide_set(True)
    return targets, contacts


def geometry_json(obj):
    select_only(obj)
    # Preserve scan detail. Only remove excess triangles; never voxel-remesh the fingers away.
    decimate=obj.modifiers.new('Scan game LOD','DECIMATE');decimate.ratio=.65
    bpy.ops.object.modifier_apply(modifier=decimate.name)
    for polygon in obj.data.polygons: polygon.use_smooth=True
    mesh=obj.data
    mesh.update();mesh.calc_loop_triangles()
    positions=np.array([v.co[:] for v in mesh.vertices])
    normals=np.array([v.normal[:] for v in mesh.vertices])
    # Cylindrical coordinates provide a consistent engraving direction across the wrist.
    uv=np.stack([np.arctan2(positions[:,2],positions[:,0])/(2*np.pi)+.5,positions[:,1]/.30],axis=1)
    faces=np.array([tri.vertices[:] for tri in mesh.loop_triangles],dtype=int)
    if len(positions)<5000 or not np.isfinite(positions).all() or not np.isfinite(normals).all():
        raise ValueError('Invalid or unexpectedly small scan mesh.')
    return {'data':{'attributes':{
        'position':{'itemSize':3,'type':'Float32Array','array':positions.round(7).ravel().tolist()},
        'normal':{'itemSize':3,'type':'Float32Array','array':normals.round(6).ravel().tolist()},
        'uv':{'itemSize':2,'type':'Float32Array','array':uv.round(6).ravel().tolist()}},
        'index':{'type':'Uint32Array','array':faces.ravel().tolist()}}}


def preview(objects, folder):
    scene=bpy.context.scene
    scene.render.engine='CYCLES';scene.cycles.samples=24;scene.cycles.device='CPU'
    scene.render.resolution_x=1200;scene.render.resolution_y=900;scene.render.resolution_percentage=100
    scene.world.use_nodes=True
    scene.world.node_tree.nodes.get('Background').inputs['Color'].default_value=(.035,.028,.022,1)
    material=bpy.data.materials.new('MAT-ivory');material.use_nodes=True
    bsdf=material.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value=(.72,.66,.52,1);bsdf.inputs['Roughness'].default_value=.64
    for obj in objects: obj.data.materials.append(material)
    camera_data=bpy.data.cameras.new('Review camera');camera=bpy.data.objects.new('Review camera',camera_data)
    bpy.context.collection.objects.link(camera);scene.camera=camera;camera_data.type='ORTHO';camera_data.ortho_scale=.42
    light_data=bpy.data.lights.new('Review key','AREA');light=bpy.data.objects.new('Review key',light_data)
    bpy.context.collection.objects.link(light);light.location=(.3,.4,.5);light_data.energy=30;light_data.shape='DISK';light_data.size=.35
    target=Vector((0,.13,.04))
    for label, location in [('front',(.24,.20,.55)),('back',(-.24,.20,-.55))]:
        camera.location=location;camera.rotation_euler=(target-camera.location).to_track_quat('-Z','Y').to_euler()
        objects[1].hide_render=True
        scene.render.filepath=str(folder/f'hand_{label}.png');bpy.ops.render.render(write_still=True)
    objects[1].hide_render=False
    # A neutral clasp review uses exactly the game's hand bases and wrist positions.
    for i,obj in enumerate(objects):
        wrist,basis=hand_frame(i)
        transform=np.eye(4);transform[:3,:3]=basis;transform[:3,3]=wrist
        obj.matrix_world=Matrix(transform.tolist())
    target=Vector((0,1.49,0));camera_data.ortho_scale=.55
    light.location=(.3,1.8,.5)
    for label, location in [('clasp',(.12,1.60,.8)),('clasp_side',(.8,1.60,.12)),('clasp_top',(.05,2.2,.05))]:
        camera.location=location;camera.rotation_euler=(target-camera.location).to_track_quat('-Z','Y').to_euler()
        scene.render.filepath=str(folder/f'{label}.png');bpy.ops.render.render(write_still=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'scanned_grip.blend'))


def main():
    if bpy.app.version < (4,2,0):
        raise RuntimeError('Blender 4.2 or newer is required.')
    # The launcher uses --factory-startup: this is a dedicated asset scene, never a user's open scene.
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    vertices,faces,chains=scan_data()
    objects=[];geometries=[];targets=[];contacts=[]
    for side in [0,1]:
        shaped=palm_to_hand(vertices,side,transition=True)
        obj=mesh_object(f'GEO-Artec-grip-{side}',shaped,faces);cut_wrist(obj)
        target,contact=pose_scan(obj,chains,side)
        worst=max(contact.items(),key=lambda item:item[1]['error_m'])
        print(f'PALM_GRIP hand {side}: max guide distance {worst[0]} {worst[1]["error_m"]*1000:.1f} mm')
        if worst[1]['error_m'] > .015:
            raise ValueError(f'Hand {side} cannot reach the palm contact guide: {worst[0]}. Model not replaced.')
        geometries.append(geometry_json(obj));objects.append(obj)
        targets.append({name:points.round(6).tolist() for name,points in target.items()})
        contacts.append(contact)
    model={'schema':'emg-scanned-grip-v1','creator':'Artec 3D','source':'https://www.artec3d.com/ko/3d-models/arm',
           'license':'CC BY 4.0','license_url':'https://creativecommons.org/licenses/by/4.0/',
           'source_sha256':SOURCE_SHA,'changes':'Opposed palm alignment with blended wrist transition, paired wrap IK, continuous skin weights and volume preservation, wrist crop and game LOD; both right hands.',
           'units':'metres','hands':geometries,'joints':targets,'contacts':contacts,
           'grip_style':GRIP_STYLE,'wrist_fraction':WRIST_FRACTION}
    folder=ROOT/'results/modeling/scanned_grip';folder.mkdir(parents=True,exist_ok=True)
    # Preview before publishing: render errors must not replace the previous usable asset.
    preview(objects,folder)
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    temporary=OUTPUT.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(model,separators=(',',':'),allow_nan=False),encoding='utf-8')
    os.replace(temporary,OUTPUT)
    print(f'SCAN_MODEL_READY: {OUTPUT}')
    print(f'REVIEW_RENDERS: {folder}')


if __name__=='__main__':
    main()
