<?php
require_once '/home/redgps/commons/helpers/MemcachedHelper.php';

$path     = '/var/www/html/web/dataservice/equipos_json/';
$archivos = getFiles($path);
$time     = time();
$contador = 0;
foreach ($archivos as $pathFile) {
    $contenido = file_get_contents($pathFile);
    $obj       = json_decode($contenido);
    if (!empty($obj)) {
        $contador++;
        echo "Guardando {$obj->nombre}\n";
        MemcachedHelper::setData($obj->nombre, $obj);
    }
}

$time = time() -$time;
echo "Tiempo $time Archivos Cargados $contador\n";

function getFiles($path){
    $comando = 'for file in '.$path.'*.json;do echo $file; done;';
    exec($comando, $resultado);
    return $resultado;
}