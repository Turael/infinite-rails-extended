param([string]$GameDir='E:\SteamLibrary\steamapps\common\Infinite Rails')
$ErrorActionPreference='Stop'
$m=Join-Path $GameDir 'InfiniteRails_Data\Managed'
$resolver=[ResolveEventHandler]{
    param($sender,$eventArgs)
    $name=$eventArgs.Name.Split(',')[0]
    $path=Join-Path $m "$name.dll"
    if(Test-Path -LiteralPath $path){return [Reflection.Assembly]::ReflectionOnlyLoadFrom($path)}
    return [Reflection.Assembly]::ReflectionOnlyLoad($eventArgs.Name)
}
[AppDomain]::CurrentDomain.add_ReflectionOnlyAssemblyResolve($resolver)
try {
    $a=[Reflection.Assembly]::ReflectionOnlyLoadFrom("$m\Assembly-CSharp.dll")
    "Assembly MVID $($a.ManifestModule.ModuleVersionId)"
    foreach($name in 'TrainManager','TrainSet','TrainSetState','TrainEntity','TrainEntityData','SignalManager','IndustryManager','IndustryBuilding','WorldData','TimeWeatherData'){
        $t=$a.GetType($name,$true)
        "[$name]"
        foreach($field in $t.GetFields(30)){
            if(!$field.IsSpecialName){ "  $($field.Attributes) $field" }
        }
        foreach($prop in $t.GetProperties(30)){
            $getter=$prop.GetGetMethod()
            if($getter){ "  property static=$($getter.IsStatic) $prop" }
        }
    }
} finally {
    [AppDomain]::CurrentDomain.remove_ReflectionOnlyAssemblyResolve($resolver)
}
